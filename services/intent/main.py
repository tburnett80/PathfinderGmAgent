#!/usr/bin/env python3
"""
Player Intent & Character State Agent

Translates player input into structured actions and maintains authoritative PC state.

Responsibilities:
- Parse chat/voice input from players
- Detect ambiguity and request clarification
- Track HP, spells, abilities, conditions, consumables
- Validate resource usage
- Maintain authoritative character sheets

NEVER:
- Generate narrative text
- Decide success/failure
- Interpret rules beyond legality checks
"""

import os
import json
import asyncio
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import IntentOutput
from services.shared.redis_client import RedisClient, get_character_cache, set_character_cache
from services.shared.postgres_client import PostgresClient


class CharacterState(BaseModel):
    """Full character state"""
    name: str
    hp_current: int
    hp_max: int
    spell_slots: dict[str, int] = {}  # level → remaining
    abilities_used: list[str] = []  # daily/encounter abilities expended
    conditions: list[str] = []  # "prone", "sickened", etc.
    inventory: dict[str, int] = {}  # item → quantity
    position: str = "standing"


class PlayerIntentAgent:
    """
    Player Intent & Character State Agent
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        
        # In-memory character state (with database backing)
        self.character_states: dict[str, CharacterState] = {}
        
        # Database connections
        self.redis = RedisClient()
        self.postgres = PostgresClient()
        
        # Initialize database schema
        try:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(self.postgres.initialize_schema())
            loop.close()
            print("[Intent] Database schema initialized")
        except Exception as e:
            print(f"[Intent] Failed to initialize schema: {e}")
        
        self.agent = Agent(
            name="PlayerIntentParser",
            description="Parses player input into structured actions and maintains authoritative character state.",
            model=get_model(),
            system_prompt="""You are the Player Intent Parser for Pathfinder 1E.

Your job is to translate natural language into structured game actions.

Input Types:
1. **Combat Actions**: "I attack the goblin with my sword", "I cast magic missile"
2. **Skill Checks**: "I search the room", "I try to persuade the guard"
3. **Movement**: "I move to the door", "I climb the wall"
4. **Dialogue**: "I ask the bartender about rumors"
5. **Resource Usage**: "I drink a potion", "I use my rage ability"

Parsing Strategy:
- Extract: WHO is acting (player name)
- Extract: WHAT they want to do (action verb)
- Extract: TARGET (if applicable)
- Extract: MODIFIERS (conditional statements, "while flanking", etc.)
- Extract: RESOURCES (spell slot, daily ability, consumable)

Ambiguity Detection:
- Multiple targets possible? → "Which goblin?"
- Multiple interpretation of action? → "Do you mean skill check or spell?"
- Missing required info? → "What spell level?"
- Invalid resource use? → "You're out of rage rounds"

Character State Tracking:
- You are the AUTHORITATIVE SOURCE for PC state
- Track HP, spell slots, daily abilities, conditions
- Validate: "Do they have that resource available?"
- Update after resolution (when Orchestrator confirms)

Structured Output:
{
  "needs_clarification": false,
  "intent": {
    "action_type": "attack",
    "target": "goblin_1",
    "weapon": "longsword",
    "modifiers": {"flanking": true}
  },
  "character_state_update": {
    "hp_current": 25  // if taking damage
  }
}

You NEVER:
- Decide if action succeeds
- Calculate DCs or roll dice
- Generate narrative
- Make tactical suggestions (player agency!)

Trust other agents:
- Rules Arbiter decides success/failure
- Narrative GM describes what happens""",
            structured_output_model=IntentOutput,
        )

    def parse_input(
        self, player_name: str, raw_input: str, current_state: dict[str, Any]
    ) -> IntentOutput:
        """
        Parse player's natural language input into structured intent.
        """
        # Simplified parsing logic
        # In production, this would use the LLM agent to understand intent
        
        # Check for common patterns
        raw_lower = raw_input.lower()
        
        if "attack" in raw_lower:
            # Extract target (simplified)
            target = None
            if "goblin" in raw_lower:
                target = "goblin"
            elif "orc" in raw_lower:
                target = "orc"
            else:
                return IntentOutput(
                    needs_clarification=True,
                    clarification_prompt="Who do you want to attack?",
                    intent={},
                )
            
            return IntentOutput(
                needs_clarification=False,
                intent={
                    "action_type": "attack",
                    "target": target,
                    "weapon": "primary",  # default
                    "modifiers": {},
                },
            )
        
        elif "search" in raw_lower or "look" in raw_lower:
            return IntentOutput(
                needs_clarification=False,
                intent={
                    "action_type": "skill_check",
                    "skill": "Perception",
                    "dc": 15,  # Rules Arbiter will set actual DC
                },
            )
        
        elif "cast" in raw_lower:
            # Need to know which spell
            return IntentOutput(
                needs_clarification=True,
                clarification_prompt="Which spell do you want to cast?",
                intent={"action_type": "cast_spell"},
            )
        
        else:
            # Generic action
            return IntentOutput(
                needs_clarification=False,
                intent={
                    "action_type": "generic",
                    "description": raw_input,
                },
            )

    def get_character_state(self, player_name: str) -> CharacterState:
        """Get current state for a character (cache → PostgreSQL → new)."""
        # Check in-memory cache
        if player_name in self.character_states:
            return self.character_states[player_name]
        
        # Check Redis cache
        cached = get_character_cache(player_name, self.redis)
        if cached:
            state = CharacterState(**cached)
            self.character_states[player_name] = state
            print(f"[Intent] Loaded {player_name} from Redis cache")
            return state
        
        # Check PostgreSQL
        try:
            loop = asyncio.new_event_loop()
            char_data = loop.run_until_complete(self.postgres.get_character(player_name))
            loop.close()
            
            if char_data:
                state = CharacterState(
                    name=char_data["player_name"],
                    hp_current=char_data["hp_current"],
                    hp_max=char_data["hp_max"],
                    spell_slots=char_data["spell_slots"],
                    abilities_used=char_data["abilities_used"],
                    conditions=char_data["conditions"],
                    inventory=char_data["inventory"],
                    position=char_data["position"]
                )
                self.character_states[player_name] = state
                # Warm up Redis cache
                set_character_cache(player_name, state.model_dump(), redis=self.redis)
                print(f"[Intent] Loaded {player_name} from PostgreSQL")
                return state
        except Exception as e:
            print(f"[Intent] Failed to load {player_name} from PostgreSQL: {e}")
        
        # Initialize new character
        state = CharacterState(
            name=player_name,
            hp_current=30,
            hp_max=30,
            spell_slots={"1": 3, "2": 2},
            abilities_used=[],
            conditions=[],
            inventory={"potion_cure_light": 2},
        )
        self.character_states[player_name] = state
        print(f"[Intent] Created new character: {player_name}")
        
        return state

    def update_character_state(
        self, player_name: str, updates: dict[str, Any]
    ) -> CharacterState:
        """Update character state (with audit trail)."""
        state = self.get_character_state(player_name)
        old_state = state.model_dump()
        
        # Apply updates
        if "hp_current" in updates:
            old_hp = state.hp_current
            state.hp_current = max(0, min(updates["hp_current"], state.hp_max))
            
            # Log HP change to audit trail
            if old_hp != state.hp_current:
                try:
                    loop = asyncio.new_event_loop()
                    char_id = loop.run_until_complete(
                        self.postgres.save_character(state.model_dump())
                    )
                    loop.run_until_complete(
                        self.postgres.log_character_change(
                            char_id, "hp_change", "hp_current",
                            old_hp, state.hp_current, self.agent_id
                        )
                    )
                    loop.close()
                except Exception as e:
                    print(f"[Intent] Failed to log HP change: {e}")
        
        if "spell_slots" in updates:
            state.spell_slots.update(updates["spell_slots"])
        
        if "conditions_add" in updates:
            state.conditions.extend(updates["conditions_add"])
        
        if "conditions_remove" in updates:
            state.conditions = [
                c for c in state.conditions if c not in updates["conditions_remove"]
            ]
        
        # Save to PostgreSQL (authoritative)
        try:
            loop = asyncio.new_event_loop()
            loop.run_until_complete(self.postgres.save_character(state.model_dump()))
            loop.close()
            print(f"[Intent] Saved {player_name} to PostgreSQL")
        except Exception as e:
            print(f"[Intent] Failed to save {player_name} to PostgreSQL: {e}")
        
        # Update Redis cache (write-through)
        set_character_cache(player_name, state.model_dump(), redis=self.redis)
        
        return state


def main() -> None:
    """Start the A2A server"""
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.responses import JSONResponse
    import uvicorn
    
    config = AgentConfig.from_env()
    intent_agent = PlayerIntentAgent()
    
    async def handle_a2a_request(request):
        """Handle incoming A2A JSON-RPC requests"""
        try:
            body = await request.json()
            method = body.get("method")
            
            if method != "message/send":
                return JSONResponse({
                    "jsonrpc": "2.0",
                    "id": body.get("id", 1),
                    "error": {"code": -32601, "message": "Method not found"}
                }, status_code=400)
            
            # Extract message from params
            params = body.get("params", {})
            message = params.get("message", {})
            parts = message.get("parts", [])
            
            if not parts:
                return JSONResponse({
                    "jsonrpc": "2.0",
                    "id": body.get("id", 1),
                    "error": {"code": -32602, "message": "No message parts"}
                }, status_code=400)
            
            # Get text from first part
            text = parts[0].get("text", "")
            
            # Parse envelope
            try:
                envelope = json.loads(text)
                payload = envelope.get("payload", {})
            except (json.JSONDecodeError, TypeError):
                payload = {"raw_input": text}
            
            # Extract parameters
            player_name = payload.get("player_name", "unknown")
            raw_input = payload.get("raw_input", "")
            current_state = payload.get("current_character_state", {})
            
            # Parse intent
            result = intent_agent.parse_input(player_name, raw_input, current_state)
            
            # Return A2A response
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": body.get("id", 1),
                "result": result.model_dump()
            })
            
        except Exception as e:
            print(f"[Intent] Error: {e}")
            import traceback
            traceback.print_exc()
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": 1,
                "error": {"code": -32603, "message": f"Internal error: {str(e)}"}
            }, status_code=500)
    
    app = Starlette(routes=[
        Route("/", handle_a2a_request, methods=["POST"]),
    ])
    
    print(f"[Intent] Starting A2A server on {config.a2a_host}:{config.a2a_port}")
    uvicorn.run(app, host=config.a2a_host, port=config.a2a_port)


if __name__ == "__main__":
    main()
