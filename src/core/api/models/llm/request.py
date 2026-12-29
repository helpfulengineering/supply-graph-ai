"""Request models for LLM credential management."""

from typing import Annotated, Optional

from pydantic import BaseModel, Field, StringConstraints

from src.core.llm.access import LLMAccess


class LLMCredentialUpsert(BaseModel):
    """Set or rotate an LLM provider API key."""

    api_key: str = Field(..., min_length=1, description="Provider API key (plaintext)")
    model: Optional[str] = Field(
        None, description="Optional default model for this provider"
    )
    activate: bool = Field(
        True,
        description="When true, hot-swap into the running LLM service as the active provider",
    )


class LLMCredentialModelUpdate(BaseModel):
    """Change which model a stored credential uses, keeping its key."""

    model: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] = (
        Field(..., description="Model name to use for this provider")
    )


class LLMAccessUpdate(BaseModel):
    """Choose who may use the language model on this node."""

    access: LLMAccess = Field(..., description="off, members, or everyone")
    signed_out_runs_per_day: Optional[int] = Field(
        None,
        ge=1,
        le=10000,
        description=(
            "With everyone: how many runs signed-out visitors may start each day, "
            "across the whole node. Left out, it keeps its current value."
        ),
    )
