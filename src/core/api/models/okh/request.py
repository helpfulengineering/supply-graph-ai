from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field

from ..base import BaseAPIRequest


class OKHUpdateRequest(BaseModel):
    """Request model for updating an OKH manifest"""

    title: str
    repo: Optional[str] = None
    version: str
    license: Dict[str, Any]
    licensor: Union[str, Dict[str, Any], List[Union[str, Dict[str, Any]]]]
    documentation_language: Union[str, List[str]]
    function: str

    description: Optional[str] = None
    intended_use: Optional[str] = None
    keywords: List[str] = Field(default_factory=list)
    project_link: Optional[str] = None
    health_safety_notice: Optional[str] = None
    contact: Optional[Dict[str, Any]] = None
    contributors: List[Dict[str, Any]] = Field(default_factory=list)
    organization: Optional[
        Union[str, Dict[str, Any], List[Union[str, Dict[str, Any]]]]
    ] = None
    image: Optional[str] = None
    version_date: Optional[str] = None
    readme: Optional[str] = None
    contribution_guide: Optional[str] = None
    manufacturing_files: List[Dict[str, Any]] = Field(default_factory=list)
    design_files: List[Dict[str, Any]] = Field(default_factory=list)
    making_instructions: List[Dict[str, Any]] = Field(default_factory=list)
    tool_list: List[str] = Field(default_factory=list)
    manufacturing_processes: List[str] = Field(default_factory=list)
    materials: List[Union[str, Dict[str, Any]]] = Field(
        default_factory=list
    )  # Allow both strings and dicts
    manufacturing_specs: Optional[Dict[str, Any]] = None
    parts: List[Dict[str, Any]] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    compatible_manifest_ids: List[str] = Field(
        default_factory=list,
        description=(
            "UUIDs of manifests with physically interchangeable components. "
            "salvage_match expands fleet search across these manifests."
        ),
    )

    # Additional fields from OKH-LOSH format
    okhv: Optional[str] = None
    id: Optional[str] = None
    development_stage: Optional[str] = None
    technology_readiness_level: Optional[str] = None
    operating_instructions: Optional[List[Dict[str, Any]]] = None
    bom: Optional[Dict[str, Any]] = None
    standards_used: Optional[List[Dict[str, Any]]] = None
    tsdc: Optional[List[Dict[str, Any]]] = None
    sub_parts: Optional[List[Dict[str, Any]]] = None
    software: Optional[List[Dict[str, Any]]] = None
    files: Optional[List[Dict[str, Any]]] = None


class OKHValidateRequest(BaseModel):
    """Request model for validating an OKH object"""

    content: Dict[str, Any]

    validation_context: Optional[str] = None


class OKHExtractRequest(BaseModel):
    """Request model for extracting requirements from an OKH object"""

    content: Dict[str, Any]


class OKHNormalizeRequest(BaseModel):
    """A manifest, possibly an unfinished draft, to derive process copies for."""

    content: Dict[str, Any]


class OKHUploadRequest(BaseModel):
    """Request model for uploading an OKH file"""

    # Optional fields for upload metadata
    description: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    validation_context: Optional[str] = None


class OKHGenerateSpendGate(BaseModel):
    """The fields an LLM-spend auth gate needs, shared by both
    generate-from-url request shapes so a dependency can type its body
    parameter against either one (#485).

    FastAPI shares a parsed body across a route and its dependencies when
    both declare a body parameter with the *same name* — `request` for both
    routes below — regardless of whether the dependency's declared type is
    this base or the route's own subclass. Carrying only these here,
    rather than collapsing every duplicated field between the two request
    models, keeps this change to what the dependency actually needs.
    """

    no_llm: bool = Field(
        False,
        description="If true, this request will not invoke an LLM.",
    )
    urls: List[str] = Field(
        default_factory=lambda: [""],
        description="One run each. A request for a single URL counts as one.",
    )


class OKHGenerateRequest(BaseModel):
    """Request model for generating OKH manifest from URL or local path"""

    url: str = Field(
        ...,
        description=(
            "Repository URL (GitHub / GitLab) **or** an absolute path to a locally "
            "cloned repository on the server filesystem.  When a local path is given "
            "the service skips network extraction and reads the directory directly."
        ),
    )

    skip_review: bool = Field(
        False, description="Skip interactive review and generate manifest directly"
    )
    verbose: bool = Field(
        False,
        description="Include file metadata in manifest (default: False for less verbose output)",
    )
    clone: bool = Field(
        True,
        description=(
            "Clone the repository locally before extraction. Default, and "
            "materially faster: a shallow clone is one compressed transfer "
            "needing no credential, where the platform API path costs one HTTP "
            "round trip per file against a shared, rate-limited token. Set false "
            "to force the API path (it fetches selectively, so it can transfer "
            "less for repositories dominated by large binaries). A failed clone "
            "falls back to the API path automatically. Ignored when `url` is "
            "already a local path."
        ),
    )
    save_clone: Optional[str] = Field(
        None,
        description=(
            "Server-side path where the cloned repository should be persisted after "
            "generation instead of being deleted.  Only used when `clone=true` and "
            "`url` is a remote URL.  Useful for caching clones so a subsequent request "
            "can pass the saved path as `url` to skip re-cloning."
        ),
    )
    no_llm: bool = Field(
        False,
        description=(
            "If true, use 3-layer generation only (no LLM). Default false: prefer "
            "LLM with chunked map-reduce when API keys are configured; otherwise "
            "automatically fall back to 3-layer."
        ),
    )


class OKHGenerateJobsRequest(BaseModel):
    """Submit one or more repository URLs for async OKH generation."""

    urls: List[str] = Field(
        ...,
        min_length=1,
        description="One or more GitHub/GitLab repository URLs (or server-local paths).",
    )
    skip_review: bool = Field(
        True, description="Skip interactive review (always true for jobs)"
    )
    verbose: bool = Field(
        False, description="Include per-field confidence in the manifest"
    )
    clone: bool = Field(True, description="Shallow-clone before extraction")
    save_clone: Optional[str] = Field(None, description="Persist clone on the server")
    no_llm: bool = Field(
        False,
        description="Force heuristic-only generation (no LLM layer)",
    )


class OKHFromStorageRequest(BaseAPIRequest):
    """Request model for retrieving OKH manifest from storage"""

    manifest_id: str = Field(
        ..., description="ID of the stored OKH manifest to retrieve"
    )


class OKHHarvestRequest(BaseModel):
    """Request model for harvesting components from one or more manifests."""

    manifest_ids: List[str] = Field(
        ..., min_length=1, description="One or more manifest UUIDs to harvest from"
    )
    replaceable_only: bool = Field(
        False, description="Return only replaceable components"
    )
    salvageable_only: bool = Field(
        False, description="Return only salvageable components"
    )
    consumable_only: bool = Field(
        False, description="Return only consumable components"
    )
    has_part_number: bool = Field(
        False, description="Return only components that have a part number"
    )
    enrich_fleet: bool = Field(
        False,
        description=(
            "When true, attach fleet availability data to each component: "
            "fleet_available_count and fleet_asset_ids from a salvage-match query"
        ),
    )
