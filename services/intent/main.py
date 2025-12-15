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
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import IntentOutput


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
        
        # In-memory character state (in production, use persistent storage)
        self.character_states: dict[str, CharacterState] = {}
        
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
        """Get current state for a character"""
        if player_name not in self.character_states:
            # Initialize new character
            self.character_states[player_name] = CharacterState(
                name=player_name,
                hp_current=30,
                hp_max=30,
                spell_slots={"1": 3, "2": 2},
                abilities_used=[],
                conditions=[],
                inventory={"potion_cure_light": 2},
            )
        return self.character_states[player_name]

    def update_character_state(
        self, player_name: str, updates: dict[str, Any]
    ) -> CharacterState:
        """Update character state (after action resolution)"""
        state = self.get_character_state(player_name)
        
        if "hp_current" in updates:
            state.hp_current = max(0, min(updates["hp_current"], state.hp_max))
        
        if "spell_slots" in updates:
            state.spell_slots.update(updates["spell_slots"])
        
        if "conditions_add" in updates:
            state.conditions.extend(updates["conditions_add"])
        
        if "conditions_remove" in updates:
            state.conditions = [
                c for c in state.conditions if c not in updates["conditions_remove"]
            ]
        
        return state


def build_agent() -> Agent:
    """Build the player intent agent for A2A server"""
    intent_agent = PlayerIntentAgent()
    return intent_agent.agent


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
