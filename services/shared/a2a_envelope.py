"""
A2A Message Envelope Schema

All inter-agent messages use this structured envelope format.
"""

from typing import Any, Literal
from pydantic import BaseModel, Field


class A2AEnvelope(BaseModel):
    """
    Standard message envelope for agent-to-agent communication.
    
    The orchestrator is the hub - all messages route through it.
    No peer-to-peer communication allowed.
    """
    sender: str = Field(..., description="Agent name that sent this message")
    recipient: str = Field(..., description="Target agent name (or 'orchestrator')")
    type: Literal["event", "query", "response", "critique"] = Field(
        ..., description="Message category"
    )
    correlation_id: str = Field(..., description="Unique ID to track request/response chains")
    payload: dict[str, Any] = Field(default_factory=dict, description="Agent-specific data")
