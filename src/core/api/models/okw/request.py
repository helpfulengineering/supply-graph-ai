from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class OKWUpdateRequest(BaseModel):
    """Request model for updating an OKW facility"""

    name: str
    location: Dict[str, Any]
    facility_status: str

    owner: Optional[Dict[str, Any]] = None
    contact: Optional[Dict[str, Any]] = None
    affiliations: List[Dict[str, Any]] = Field(default_factory=list)
    opening_hours: Optional[str] = None
    description: Optional[str] = None
    date_founded: Optional[str] = None
    access_type: str = "RESTRICTED"
    wheelchair_accessibility: Optional[str] = None
    equipment: List[Dict[str, Any]] = Field(default_factory=list)
    manufacturing_processes: List[str] = Field(default_factory=list)
    typical_batch_size: Optional[str] = None
    floor_size: Optional[int] = None
    storage_capacity: Optional[str] = None
    typical_materials: List[Dict[str, Any]] = Field(default_factory=list)
    certifications: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)
    expected_revision: Optional[str] = Field(
        default=None,
        description="Refuse with 412 unless the facility still has this revision",
    )


class OKWValidateRequest(BaseModel):
    """Request model for validating an OKW object"""

    content: Dict[str, Any]

    validation_context: Optional[str] = None


class OKWExtractRequest(BaseModel):
    """Request model for extracting capabilities from an OKW object"""

    content: Dict[str, Any]
