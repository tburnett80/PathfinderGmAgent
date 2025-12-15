#!/usr/bin/env python3
"""
Foundry VTT Bridge Agent

Synchronizes game state between the GM system and Foundry VTT.

This is the ONLY agent allowed to communicate with Foundry.

Responsibilities:
- Receive player chat, dice rolls, token movement from Foundry
- Send chat messages, token updates, initiative order, HP/status to Foundry
- Translate between Foundry's data format and internal A2A messages

NEVER:
- Reason about game logic
- Decide action outcomes
- Generate narrative text
"""

import os
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import FoundryCommandOutput


class FoundryEvent(BaseModel):
    """Inbound event from Foundry"""
    event_type: str
    player_id: str
    data: dict[str, Any]


class FoundryBridgeAgent:
    """
    Foundry VTT Bridge - UI Integration Layer
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        self.foundry_api_url = self.config.foundry_url
        
        self.agent = Agent(
            name="FoundryBridge",
            description="Synchronizes game state between the GM system and Foundry VTT. Only agent that communicates with Foundry.",
            model=get_model(),
            system_prompt="""You are the Foundry VTT Bridge for Pathfinder 1E.

You are the ONLY agent that talks to Foundry VTT.

Inbound (Foundry → GM System):
1. **Player Chat**: /say, /whisper commands
2. **Dice Rolls**: attack rolls, skill checks, saves
3. **Token Movement**: position updates on map
4. **Turn Tracking**: initiative order changes

Outbound (GM System → Foundry):
1. **Chat Messages**: GM narration, NPC dialogue
2. **Token Updates**: HP, conditions, position
3. **Initiative Order**: combat tracker
4. **Scene Changes**: map transitions
5. **Dice Requests**: "Roll Reflex save DC 15"

Data Translation:
- Convert Foundry's token IDs to character names
- Map condition icons to Pathfinder condition names
- Translate dice notation (Foundry format ↔ standard)

API Format (Example):
{
  "accepted": true,
  "commands": [
    {
      "type": "chat_message",
      "content": "The goblin screeches in pain!",
      "speaker": "GM"
    },
    {
      "type": "update_token",
      "token_id": "abc123",
      "hp": 15
    }
  ]
}

You NEVER:
- Make game logic decisions
- Generate narrative (forward from Narrative GM)
- Calculate mechanics (forward from Rules Arbiter)

You are a TRANSLATOR and SYNCHRONIZER only.""",
            structured_output_model=FoundryCommandOutput,
        )

    def handle_foundry_event(self, event: FoundryEvent) -> dict[str, Any]:
        """
        Process an inbound event from Foundry.
        Translate to A2A envelope and forward to Orchestrator.
        """
        if event.event_type == "player_chat":
            # Player sent a message
            return {
                "type": "player_input",
                "player_name": event.data.get("player_name"),
                "message": event.data.get("message"),
            }
        
        elif event.event_type == "dice_roll":
            # Player rolled dice
            return {
                "type": "dice_result",
                "player_name": event.data.get("player_name"),
                "roll": event.data.get("total"),
                "formula": event.data.get("formula"),
            }
        
        elif event.event_type == "token_move":
            # Token moved on map
            return {
                "type": "movement",
                "token": event.data.get("token_name"),
                "position": event.data.get("position"),
            }
        
        else:
            return {"type": "unknown", "event": event.event_type}

    def send_to_foundry(self, commands: list[dict[str, Any]]) -> FoundryCommandOutput:
        """
        Send commands to Foundry VTT.
        In production, this would make HTTP/WebSocket calls.
        """
        # Validate commands
        accepted = True
        processed_commands = []
        
        for cmd in commands:
            cmd_type = cmd.get("type")
            
            if cmd_type == "chat_message":
                # Send chat message
                processed_commands.append({
                    "type": "chat_message",
                    "content": cmd.get("content"),
                    "speaker": cmd.get("speaker", "GM"),
                })
            
            elif cmd_type == "update_token":
                # Update token state
                processed_commands.append({
                    "type": "update_token",
                    "token_id": cmd.get("token_id"),
                    "hp": cmd.get("hp"),
                    "conditions": cmd.get("conditions", []),
                })
            
            elif cmd_type == "update_initiative":
                # Update combat tracker
                processed_commands.append({
                    "type": "update_initiative",
                    "order": cmd.get("order", []),
                })
            
            else:
                # Unknown command type
                accepted = False
        
        return FoundryCommandOutput(
            accepted=accepted,
            commands=processed_commands,
        )


def build_agent() -> Agent:
    """Build the Foundry bridge agent for A2A server"""
    bridge = FoundryBridgeAgent()
    return bridge.agent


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
