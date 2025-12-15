#!/usr/bin/env python3
"""
GM Orchestrator Agent

Central authority and router for the Pathfinder 1E Autonomous GM system.
This is the hub - all agent communication flows through here.

Responsibilities:
- Maintain current game phase (exploration, social, combat, downtime)
- Route player input to appropriate agents
- Decide which agent output becomes authoritative
- Apply pacing and difficulty adjustments
- Accept/reject Critic feedback
- Escalate uncertainty to human GM

NEVER:
- Narrate to players directly
- Interpret Pathfinder rules
- Talk to Foundry
"""

import os
import json
import uuid
import asyncio
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import (
    GamePhase,
    OrchestratorDecision,
    PlayerInputRequest,
    ActionRequest,
    SceneDescriptionRequest,
    LoreQueryRequest,
    CritiqueRequest,
)
from services.shared.a2a_envelope import A2AEnvelope
from services.shared.a2a_client import A2AClient, get_agent_url


class OrchestratorAgent:
    """
    GM Orchestrator - System Authority & Flow Controller
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        self.game_phase = GamePhase(phase="exploration")
        
        # Agent URLs from config
        env_map = self.config.agent_addresses
        self.narrative_url = env_map.get("narrative", "http://narrative:9000/")
        self.rules_url = env_map.get("rules", "http://rules:9000/")
        self.intent_url = env_map.get("intent", "http://intent:9000/")
        self.lore_url = env_map.get("lore", "http://lore:9000/")
        self.foundry_url = env_map.get("foundry", "http://foundry_bridge:9000/")
        self.critic_url = env_map.get("critic", "http://critic:9000/")
        
        # Initialize Strands Agent
        self.agent = Agent(
            name="OrchestratorGM",
            description="Central authority and router for Pathfinder 1E Autonomous GM system. Manages game flow and coordinates all specialist agents.",
            model=get_model(),
            system_prompt="""You are the GM Orchestrator for Pathfinder 1E.

You are the CENTRAL AUTHORITY. You control game flow and routing.

Your responsibilities:
1. Track game phase: exploration, social, combat, downtime
2. Route incoming player actions to the correct specialist agent
3. Coordinate multi-agent workflows (e.g., Intent → Rules → Narrative)
4. Apply pacing adjustments (speed up exploration, slow down combat)
5. Accept or reject Critic suggestions
6. Escalate ambiguous situations to human GM

Decision-making priorities:
1. Player agency first - never railroad
2. Rules consistency - defer to Rules Arbiter
3. Narrative quality - trust Narrative GM
4. Canon accuracy - trust Lore Agent
5. Fairness - listen to Critic

You NEVER:
- Generate narrative text for players
- Calculate DCs or interpret rules
- Talk to Foundry VTT
- Make mechanical decisions

When routing, consider:
- "I attack the goblin" → Intent → Rules → Narrative
- "I search the room" → Intent → Rules (for DC) → Lore (for what's found) → Narrative
- "What does the NPC say?" → Narrative (with Lore context)
- Phase transitions (exploration → combat) trigger Rules agent for initiative

Your output is routing decisions, not player-facing content."""
        )

    async def handle_player_input(self, raw_input: str, player_name: str) -> dict[str, Any]:
        """
        Main entry point for player actions.
        Routes through Intent → Rules → Narrative pipeline.
        """
        correlation_id = str(uuid.uuid4())
        
        # Step 1: Parse intent
        intent_client = A2AClient(self.intent_url)
        intent_envelope = A2AEnvelope(
            sender="orchestrator",
            recipient="intent",
            type="query",
            correlation_id=correlation_id,
            payload={
                "player_name": player_name,
                "raw_input": raw_input,
                "current_character_state": {},  # TODO: fetch from Intent agent's memory
            },
        )
        intent_response = intent_client.send_message(intent_envelope)
        
        # Check for clarification needed
        intent_data = intent_response.get("result", {})
        if intent_data.get("needs_clarification"):
            return {
                "status": "clarification_needed",
                "prompt": intent_data.get("clarification_prompt"),
            }
        
        # Step 2: Adjudicate with Rules
        rules_client = A2AClient(self.rules_url)
        rules_envelope = A2AEnvelope(
            sender="orchestrator",
            recipient="rules",
            type="query",
            correlation_id=correlation_id,
            payload={
                "player_name": player_name,
                "action_type": intent_data["intent"].get("action_type", "generic"),
                "target": intent_data["intent"].get("target"),
                "modifiers": intent_data["intent"].get("modifiers", {}),
            },
        )
        rules_response = rules_client.send_message(rules_envelope)
        rules_data = rules_response.get("result", {})
        
        # Step 3: Generate narrative
        narrative_client = A2AClient(self.narrative_url)
        narrative_envelope = A2AEnvelope(
            sender="orchestrator",
            recipient="narrative",
            type="query",
            correlation_id=correlation_id,
            payload={
                "action": raw_input,
                "outcome": rules_data.get("outcome"),
                "mechanical_details": rules_data.get("details", {}),
                "scene_context": self.game_phase.scene_context,
            },
        )
        narrative_response = narrative_client.send_message(narrative_envelope)
        narrative_data = narrative_response.get("result", {})
        
        # Step 4: Optional Critic review
        # (Skip for now - implement after basic flow works)
        
        return {
            "status": "success",
            "narrative": narrative_data.get("text"),
            "mechanics": rules_data,
            "correlation_id": correlation_id,
        }

    async def handle_scene_transition(self, location: str, npcs_present: list[str]) -> dict[str, Any]:
        """
        Generate new scene description when players move.
        """
        correlation_id = str(uuid.uuid4())
        
        # Query lore for location details
        lore_client = A2AClient(self.lore_url)
        lore_envelope = A2AEnvelope(
            sender="orchestrator",
            recipient="lore",
            type="query",
            correlation_id=correlation_id,
            payload={"query": f"Location: {location}", "context": {}},
        )
        lore_response = lore_client.send_message(lore_envelope)
        lore_data = lore_response.get("result", {})
        
        # Generate scene description
        narrative_client = A2AClient(self.narrative_url)
        narrative_envelope = A2AEnvelope(
            sender="orchestrator",
            recipient="narrative",
            type="query",
            correlation_id=correlation_id,
            payload={
                "location": location,
                "npcs_present": npcs_present,
                "lore_context": lore_data.get("snippets", []),
                "time_of_day": "afternoon",  # TODO: track time
            },
        )
        narrative_response = narrative_client.send_message(narrative_envelope)
        
        return narrative_response.get("result", {})


def build_agent() -> Agent:
    """Build the orchestrator agent for A2A server"""
    orchestrator = OrchestratorAgent()
    return orchestrator.agent


def main() -> None:
    """Start the A2A server"""
    config = AgentConfig.from_env()
    A2AServer(build_agent()).serve(
        app_type="starlette",
        host=config.a2a_host,
        port=config.a2a_port
    )


if __name__ == "__main__":
    main()
