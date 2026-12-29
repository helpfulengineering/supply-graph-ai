from typing import Any, Dict, List
from urllib.parse import urlparse

from ...models.base.base_extractors import (
    BaseExtractor,
    ExtractionFlag,
    ExtractionMetadata,
    ExtractionQuality,
)
from ...models.base.base_types import NormalizedCapabilities, NormalizedRequirements
from ...models.okh import OKHManifest, ProcessRequirement


class OKHExtractor(BaseExtractor):
    """Implementation of BaseExtractor for OKH data"""

    def __init__(self):
        super().__init__()
        self.okh_manifest = None

    def _initial_parse_requirements(self, content: Dict[str, Any]) -> OKHManifest:
        """Initial parsing of OKH requirements data"""
        try:
            # Check if content is already an OKH manifest
            if isinstance(content, OKHManifest):
                self.okh_manifest = content
                return content

            # Otherwise, parse the dictionary into an OKH manifest
            self.okh_manifest = OKHManifest.from_dict(content)
            return self.okh_manifest
        except Exception as e:
            # Log the error
            parsing_error = f"Error parsing OKH content: {str(e)}"

            # Create an extraction result with error
            metadata = ExtractionMetadata(
                extraction_quality=ExtractionQuality.INSUFFICIENT,
                flags=[ExtractionFlag.REQUIRES_HUMAN_VERIFICATION],
                processing_logs=[parsing_error],
            )

            # Return empty manifest
            return OKHManifest(
                title="",
                repo="",
                version="",
                license=None,
                licensor="",
                documentation_language="",
                function="",
            )

    def _detailed_extract_requirements(
        self, parsed_data: OKHManifest
    ) -> NormalizedRequirements:
        """Extract detailed requirements from OKH manifest.

        Each requirement dict may include optional "source" and "part_name" for
        explanation transparency: source is "process_requirements" | "manufacturing_processes" | "part",
        and part_name is set when source is "part".
        """
        process_req_dicts: List[Dict[str, Any]] = []

        # Add requirements from manufacturing specs
        if parsed_data.manufacturing_specs:
            for req in parsed_data.manufacturing_specs.process_requirements:
                d = self._convert_process_req_to_dict(req)
                d["source"] = "process_requirements"
                process_req_dicts.append(d)

        # Extract implicit requirements from manufacturing processes
        for process in parsed_data.manufacturing_processes:
            req = ProcessRequirement(
                process_name=process,
                parameters={},
                validation_criteria={},
                required_tools=[],
            )
            d = self._convert_process_req_to_dict(req)
            d["source"] = "manufacturing_processes"
            process_req_dicts.append(d)

        # Extract requirements from parts
        for part in parsed_data.parts:
            for tsdc in part.tsdc:
                params = (
                    part.manufacturing_params.copy()
                    if hasattr(part, "manufacturing_params")
                    else {}
                )
                params["material"] = part.material
                req = ProcessRequirement(
                    process_name=tsdc,
                    parameters=params,
                    validation_criteria={},
                    required_tools=[],
                )
                d = self._convert_process_req_to_dict(req)
                d["source"] = "part"
                d["part_name"] = getattr(part, "name", None) or ""
                d["outer_dimensions"] = part.outer_dimensions
                process_req_dicts.append(d)

        # Build normalized requirements content
        content = {
            "id": str(parsed_data.id),
            "name": parsed_data.title,
            "version": parsed_data.version,
            "processes": [d["process_name"] for d in process_req_dicts],
            "materials": [m.material_id for m in parsed_data.materials],
            "tools": parsed_data.tool_list.copy() if parsed_data.tool_list else [],
            "process_requirements": process_req_dicts,
            "tsdcs": parsed_data.tsdc.copy() if parsed_data.tsdc else [],
            "parts": [self._convert_part_to_dict(part) for part in parsed_data.parts],
        }

        # Add dimensions if available
        if (
            parsed_data.manufacturing_specs
            and parsed_data.manufacturing_specs.outer_dimensions
        ):
            content["outer_dimensions"] = (
                parsed_data.manufacturing_specs.outer_dimensions
            )

        # Create confidence scores
        confidence_scores = {
            "name": 1.0 if parsed_data.title else 0.0,
            "processes": 1.0 if process_req_dicts else 0.0,
            "materials": 1.0 if parsed_data.materials else 0.0,
            "tools": 1.0 if parsed_data.tool_list else 0.0,
            "tsdcs": 1.0 if parsed_data.tsdc else 0.0,
        }

        # Create extraction metadata
        metadata = ExtractionMetadata(
            source_document=parsed_data.repo,
            confidence_scores=confidence_scores,
            processing_logs=[
                f"Extracted {len(process_req_dicts)} process requirements"
            ],
        )

        # Create normalized requirements with metadata
        # Use domain from manifest if set, otherwise default to manufacturing for backward compatibility
        domain = (
            parsed_data.domain
            if hasattr(parsed_data, "domain") and parsed_data.domain
            else "manufacturing"
        )
        requirements = NormalizedRequirements(content=content, domain=domain)

        return requirements

    def _validate_and_refine_requirements(
        self, extracted_data: NormalizedRequirements
    ) -> NormalizedRequirements:
        """Validate and refine extracted requirements"""
        return extracted_data

    @staticmethod
    def _normalize_process(process: str) -> str:
        """Normalize a process identifier to a human-readable name.

        Handles Wikipedia TSDC URLs by extracting the article title and
        converting underscores to spaces. Non-URL strings are returned as-is.

        Examples:
          "https://en.wikipedia.org/wiki/Laser_cutting" -> "Laser cutting"
          "https://en.wikipedia.org/wiki/Fused_filament_fabrication" -> "Fused filament fabrication"
          "LASER" -> "LASER"
        """
        if not process:
            return process
        try:
            parsed = urlparse(process)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                path = parsed.path.rstrip("/")
                # Take only the final path segment (wiki article name)
                article = path.split("/")[-1]
                return article.replace("_", " ")
        except Exception:
            pass
        return process

    def _initial_parse_capabilities(self, content: Dict[str, Any]) -> Dict:
        """Initial parsing of capabilities data"""
        return content

    def _detailed_extract_capabilities(
        self, parsed_data: Dict
    ) -> NormalizedCapabilities:
        """Extract detailed capabilities from facility data"""
        # Extract manufacturing processes from top-level field first
        processes = []

        # Extract from top-level manufacturing_processes field (primary source)
        if (
            "manufacturing_processes" in parsed_data
            and parsed_data["manufacturing_processes"]
        ):
            top_level_processes = parsed_data["manufacturing_processes"]
            if isinstance(top_level_processes, list):
                processes.extend(top_level_processes)
            else:
                processes.append(top_level_processes)

        # Also extract manufacturing processes from equipment (secondary source)
        equipment = parsed_data.get("equipment", [])

        for eq in equipment:
            if isinstance(eq, dict):
                # Extract from manufacturing_process field
                if "manufacturing_process" in eq and eq["manufacturing_process"]:
                    processes.append(eq["manufacturing_process"])
                # Extract from manufacturing_processes field (if it exists in equipment)
                if "manufacturing_processes" in eq and eq["manufacturing_processes"]:
                    if isinstance(eq["manufacturing_processes"], list):
                        processes.extend(eq["manufacturing_processes"])
                    else:
                        processes.append(eq["manufacturing_processes"])

        # Normalize process identifiers (e.g. Wikipedia URLs → human-readable names)
        processes = [self._normalize_process(p) for p in processes]

        # Remove duplicates while preserving order
        processes = list(dict.fromkeys(processes))

        # Convert processes to capability format
        capabilities = []
        for process in processes:
            capabilities.append(
                {
                    "process_name": process,
                    "parameters": {},
                    "validation_criteria": {},
                    "required_tools": [],
                    "notes": "",
                }
            )

        # Build normalized capabilities content
        content = {
            "id": parsed_data.get("id", ""),
            "name": parsed_data.get("name", ""),
            "processes": processes,
            "capabilities": capabilities,
            "equipment": parsed_data.get("equipment", []),
            "materials": parsed_data.get("typical_materials", []),
            "access_type": parsed_data.get("access_type", ""),
            "facility_status": parsed_data.get("facility_status", ""),
        }

        # Create confidence scores
        confidence_scores = {
            "name": 1.0 if parsed_data.get("name") else 0.0,
            "processes": 1.0 if processes else 0.0,
            "equipment": 1.0 if parsed_data.get("equipment") else 0.0,
            "materials": 1.0 if parsed_data.get("typical_materials") else 0.0,
        }

        # Create extraction metadata
        metadata = ExtractionMetadata(
            confidence_scores=confidence_scores,
            processing_logs=[f"Extracted {len(capabilities)} capabilities"],
        )

        # Create normalized capabilities with metadata
        # Use domain from facility data if set, otherwise default to manufacturing for backward compatibility
        domain = (
            parsed_data.get("domain")
            if isinstance(parsed_data, dict)
            else (
                getattr(parsed_data, "domain", None)
                if hasattr(parsed_data, "domain")
                else None
            )
        )
        domain = domain if domain else "manufacturing"
        normalized_capabilities = NormalizedCapabilities(
            content=content, domain=domain, confidence=1.0, metadata=metadata
        )

        return normalized_capabilities

    def _get_critical_fields(self, extraction_type: str) -> List[str]:
        """Define critical fields for quality assessment"""
        if extraction_type == "requirements":
            return ["name", "processes", "materials", "tools", "tsdcs"]
        return []

    def _convert_process_req_to_dict(self, req: ProcessRequirement) -> Dict:
        """Convert process requirement to dictionary"""
        return {
            "process_name": req.process_name,
            "parameters": req.parameters,
            "validation_criteria": req.validation_criteria,
            "required_tools": req.required_tools,
            "notes": req.notes,
        }

    def _convert_part_to_dict(self, part) -> Dict:
        """Convert part to dictionary"""
        # Handle different part object types
        if hasattr(part, "to_dict"):
            return part.to_dict()

        # Basic conversion for simple part objects
        result = {
            "name": getattr(part, "name", ""),
            "id": str(getattr(part, "id", "")),
            "tsdc": getattr(part, "tsdc", []),
            "material": getattr(part, "material", None),
        }

        # Add other fields if available
        for field in ["source", "export", "auxiliary", "image"]:
            if hasattr(part, field):
                result[field] = getattr(part, field)

        return result
