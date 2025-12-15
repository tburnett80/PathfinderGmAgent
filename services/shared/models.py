"""
Pydantic Models for Agent I/O Schemas

Each agent has a structured output model for schema validation.
"""

from typing import Any, Literal
from pydantic import BaseModel, Field


# ===== Orchestrator Models =====

class GamePhase(BaseModel):
    """Current phase of gameplay"""
    phase: Literal["exploration", "social", "combat", "downtime"]
    scene_context: dict[str, Any] = Field(default_factory=dict)
    active_participants: list[str] = Field(default_factory=list)


class OrchestratorDecision(BaseModel):
    """Orchestrator's routing and authority decision"""
    target_agent: str
    action: str
    reasoning: str
    escalate_to_human: bool = False


# ===== Narrative GM Models =====

class NarrativeOutput(BaseModel):
    """
    Player-facing narrative text only.
    MUST NOT contain mechanics, dice rolls, or rule references.
    """
    text: str = Field(..., description="Immersive scene description or NPC dialogue")
    tone_tags: list[str] = Field(default_factory=list, description="e.g., ['tense', 'mysterious']")


class SceneDescriptionRequest(BaseModel):
    """Request for scene description from Narrative GM"""
    location: str
    time_of_day: str
    weather: str = "clear"
    npcs_present: list[str] = Field(default_factory=list)
    recent_events: list[str] = Field(default_factory=list)
    correlation_id: str


# ===== Rules & Combat Arbiter Models =====

class RulesOutput(BaseModel):
    """
    Mechanical results only - NO narration allowed.
    """
    outcome: Literal["success", "failure", "partial", "critical_success", "critical_failure"]
    details: dict[str, Any] = Field(
        default_factory=dict,
        description="DCs, modifiers, damage, conditions, etc."
    )
    next_turn_order: list[str] = Field(default_factory=list, description="Initiative order if in combat")


class ActionRequest(BaseModel):
    """Request to adjudicate a player action"""
    player_name: str
    action_type: str  # "attack", "skill_check", "spell_cast", etc.
    target: str | None = None
    modifiers: dict[str, int] = Field(default_factory=dict)
    correlation_id: str


class CombatRoundRequest(BaseModel):
    """Request to process one combat round"""
    participants: list[dict[str, Any]]
    initiative_order: list[str]
    environment_effects: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str


# ===== Player Intent & Character State Models =====

class IntentOutput(BaseModel):
    """
    Structured player intent with validation.
    Tracks authoritative PC state.
    """
    needs_clarification: bool = False
    clarification_prompt: str | None = None
    intent: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured action: {action, target, resources_used, etc.}"
    )
    character_state_update: dict[str, Any] = Field(
        default_factory=dict,
        description="HP, spell slots, abilities, conditions"
    )


class PlayerInputRequest(BaseModel):
    """Raw player input to parse"""
    player_name: str
    raw_input: str
    current_character_state: dict[str, Any]
    correlation_id: str


# ===== Module & Lore Agent Models =====

class LoreOutput(BaseModel):
    """
    Canon knowledge lookup response.
    Flags canon violations.
    """
    canon_ok: bool = True
    violations: list[str] = Field(default_factory=list)
    snippets: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Relevant lore chunks from modules or SRD"
    )


class LoreQueryRequest(BaseModel):
    """Request for lore/rules lookup"""
    query: str
    context: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str


# ===== Foundry Bridge Models =====

class FoundryCommandOutput(BaseModel):
    """
    Commands to send to Foundry VTT.
    This agent is the ONLY one allowed to talk to Foundry.
    """
    accepted: bool
    commands: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Foundry API calls: chat messages, token updates, etc."
    )


class FoundryEventRequest(BaseModel):
    """Inbound event from Foundry (player chat, dice roll, token move)"""
    event_type: str
    player_id: str
    data: dict[str, Any]
    correlation_id: str


# ===== GM Critic Models =====

class CritiqueOutput(BaseModel):
    """
    Quality and fairness review.
    NEVER blocks gameplay - only suggests improvements.
    """
    severity: Literal["low", "medium", "high"]
    notes: list[str] = Field(default_factory=list)
    suggested_improvements: list[str] = Field(default_factory=list)
    escalate: bool = False


class CritiqueRequest(BaseModel):
    """Request to review an agent's output"""
    agent_name: str
    output_type: str
    content: dict[str, Any]
    context: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str
