"""What a design needs, one requirement at a time, and how a facility meets it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ...matching.machine_fit import MachineFit, PartSize, SizeSource
from ...models.match_explanation import (
    MatchLayer,
    MatchStatus,
    RequirementMatchDetail,
)
from ...taxonomy import taxonomy
from ._layer_cascade import LayerEvaluation


@dataclass(frozen=True)
class Requirement:
    process: str
    #: Every size that must be made with this process. Empty when none is known.
    sizes: tuple[PartSize, ...] = ()
    size_source: Optional[SizeSource] = None
    #: "process_requirements", "manufacturing_processes" or "part".
    source: Optional[str] = None
    part_name: Optional[str] = None


def read_requirements(
    extracted: List[Dict[str, Any]], largest_part: Optional[PartSize] = None
) -> List[Requirement]:
    """The extractor's requirements, each with the sizes the design states for it.

    A design often names a process twice: on a part, with a size, and for the whole
    design, without. The entry without takes every size stated for that process or a
    more specific one. A part never does: its own size is what matters. Where the
    design states nothing, ``largest_part`` stands in.
    """
    named = [
        (process, entry, _stated_size(entry))
        for entry in extracted
        if (process := entry.get("process_name", "").strip())
    ]
    requirements = []
    for process, entry, size in named:
        sizes = [size] if size else []
        if not size and entry.get("source") != "part":
            sizes = [s for other, _, s in named if s and _covers(process, other)]
        source: Optional[SizeSource] = "design" if sizes else None
        if largest_part and not sizes:
            sizes, source = [largest_part], "request"
        requirements.append(
            Requirement(
                process=process,
                sizes=tuple(dict.fromkeys(sizes)),
                size_source=source,
                source=entry.get("source"),
                part_name=entry.get("part_name"),
            )
        )
    return requirements


def _stated_size(entry: Dict[str, Any]) -> Optional[PartSize]:
    parameters = entry.get("parameters") or {}
    return (
        PartSize.parse(entry.get("outer_dimensions"))
        or PartSize.parse(parameters.get("outer_dimensions"))
        or PartSize.parse(parameters.get("dimensions"))
    )


def _covers(process: str, other: str) -> bool:
    """Whether ``other`` is the same process, or a more specific one."""
    wanted, found = taxonomy.normalize(process), taxonomy.normalize(other)
    if not wanted or not found:
        return process.lower() == other.lower()
    return wanted in (found, *taxonomy.get_ancestors(found))


@dataclass(frozen=True)
class RequirementMatch:
    """How a facility meets one requirement, or that it does not."""

    requirement: Requirement
    #: What meets it, as the facility wrote it. None when nothing does.
    capability: Optional[str] = None
    layer: Optional[LayerEvaluation] = None
    #: Set when a machine was compared, also if it does not fit.
    fit: Optional[MachineFit] = None

    @property
    def met(self) -> bool:
        return self.layer is not None

    @property
    def size_verdict(self) -> str:
        """What a match says about size: see ``SupplyTree.machine_fit``."""
        if self.met and self.fit:
            if self.fit.outcome == "unverified":
                return "unverified"
            return "verified" if self.fit.size_source else "not_applicable"
        # A size was asked for, and the facility only says it can do the process.
        process = taxonomy.normalize(self.requirement.process) or ""
        if (
            self.met
            and self.requirement.sizes
            and taxonomy.get_size_check(process) != "none"
        ):
            return "unverified"
        return "not_applicable"

    def detail(self) -> RequirementMatchDetail:
        process, capability = self.requirement.process, self.capability
        detail = RequirementMatchDetail(
            requirement_value=process,
            status=MatchStatus.NOT_MATCHED,
            explanation=f"No matching capability for requirement '{process}'",
            requirement_source=self.requirement.source,
            requirement_part_name=self.requirement.part_name,
            machine_fit=self.fit,
        )
        if self.layer:
            layer = self.layer
            detail.status = MatchStatus.MATCHED
            detail.confidence = layer.confidence
            detail.matched_capability = capability
            detail.matching_layer = MatchLayer(layer.layer)
            detail.rule_id = layer.rule_id
            if layer.rule_id:
                detail.evidence = {"rule_id": layer.rule_id}
            detail.explanation = {
                "direct": f"Exact or normalized match: '{process}' ↔ '{capability}'",
                "heuristic": f"Rule match: {layer.rule_id or 'heuristic'}",
                "nlp": f"Semantic similarity above threshold for '{process}' "
                f"and '{capability}'",
            }[layer.layer]
            if layer.notes and layer.layer != "nlp":
                detail.explanation += f" ({'; '.join(layer.notes)})"
        if self.fit:
            detail.explanation = self.fit.reason
        return detail
