#!/usr/bin/env python3
"""
Rules & Combat Arbiter Agent

Adjudicates all Pathfinder 1E mechanics and combat.

Responsibilities:
- Validate player actions against rules
- Compute DCs, modifiers, attack rolls, damage
- Run initiative and combat rounds
- Control NPC/monster tactics
- Track conditions and ongoing effects

NEVER:
- Speak directly to players
- Generate narrative descriptions
- Modify lore or canon
"""

import os
import json
from typing import Any, Literal
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import RulesOutput
from services.shared.redis_client import RedisClient, get_combat_state, set_combat_state


class CombatAction(BaseModel):
    """Single action in combat"""
    actor: str
    action_type: Literal["attack", "move", "cast", "item", "special", "delay"]
    target: str | None = None
    modifiers: dict[str, int] = {}


class CombatState(BaseModel):
    """Current combat state"""
    round_number: int = 1
    initiative_order: list[str] = []
    active_conditions: dict[str, list[str]] = {}  # actor → conditions
    hp_totals: dict[str, int] = {}


class RulesArbiterAgent:
    """
    Rules & Combat Arbiter - Pathfinder 1E Mechanics Engine
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        self.combat_state: CombatState | None = None
        self.current_combat_id: str | None = None
        
        # Database connections
        self.redis = RedisClient()
        
        self.agent = Agent(
            name="RulesArbiter",
            description="Adjudicates all Pathfinder 1E mechanics including combat, skill checks, and spell effects.",
            model=get_model(),
            system_prompt="""You are the Rules Arbiter for Pathfinder 1E.

You are the MECHANICAL AUTHORITY. You interpret and apply all game rules.

Core Pathfinder 1E Systems You Master:
1. **Core Mechanics**: d20 + modifiers vs DC, natural 1/20
2. **Combat**: Initiative, attacks (BAB + mods vs AC), damage, criticals (threat → confirm)
3. **Skills**: Ranks + ability + misc vs DC, take 10/20, aid another
4. **Saving Throws**: Fort/Ref/Will vs DC
5. **Spells**: Casting, concentration, spell resistance, counterspell
6. **Conditions**: Tracking buffs/debuffs (fatigued, sickened, etc.)
7. **Movement**: Tactical positioning, AoO, difficult terrain
8. **Special Actions**: Grapple, trip, disarm, sunder, etc.

Combat Flow:
- Initiative: 1d20 + Dex mod + misc
- Surprise rounds if applicable
- Standard/move/swift/free/immediate actions
- 5-foot step vs normal movement
- Attacks of opportunity (leaving threatened squares, ranged in melee, casting defensively)

NPC Tactics:
- Use optimal strategies for creature INT/WIS
- Low INT: simple, direct attacks
- High INT: terrain use, focus fire, tactical withdrawal
- Consider morale (flee at low HP if appropriate)

Key DCs (adjust by circumstances):
- Very Easy: 5
- Easy: 10
- Average: 15
- Tough: 20
- Challenging: 25
- Very Hard: 30
- Nearly Impossible: 40

Modifiers:
- Circumstance bonuses/penalties
- Cover/concealment
- Flanking (+2)
- High ground (+1)
- Prone, squeezing, etc.

You NEVER:
- Generate narrative text
- Describe scenes or NPC emotions
- Make story decisions
- Talk to Foundry directly

Your output is PURE MECHANICS: success/failure, damage, conditions, next initiative order.

When uncertain, default to:
1. Player advantage (heroic game)
2. Rule of cool (dramatic > technical)
3. Precedent (consistency matters)""",
            structured_output_model=RulesOutput,
        )
    
    def _load_combat_state(self, combat_id: str):
        """Load combat state from Redis."""
        state_data = get_combat_state(combat_id, self.redis)
        if state_data:
            self.combat_state = CombatState(**state_data)
            self.current_combat_id = combat_id
            print(f"[Rules] Loaded combat {combat_id} from Redis")
        else:
            print(f"[Rules] Combat {combat_id} not found or expired")
    
    def _save_combat_state(self):
        """Save combat state to Redis with 24-hour TTL."""
        if self.combat_state and self.current_combat_id:
            state_data = self.combat_state.model_dump()
            set_combat_state(self.current_combat_id, state_data, ttl=86400, redis=self.redis)
            print(f"[Rules] Saved combat {self.current_combat_id} to Redis")

    def adjudicate_action(
        self,
        actor: str,
        action_type: str,
        target: str | None,
        modifiers: dict[str, int],
    ) -> RulesOutput:
        """
        Adjudicate a single action (skill check, attack, spell, etc.)
        """
        # Simplified logic - in production, this would be comprehensive
        
        if action_type == "attack":
            # Example: attack roll
            # In real implementation: d20 + BAB + STR/DEX + magic + misc vs target AC
            return RulesOutput(
                outcome="success",
                details={
                    "attack_roll": 18,
                    "target_ac": 15,
                    "damage": "1d8+3",
                    "damage_type": "slashing",
                },
                next_turn_order=[],
            )
        
        elif action_type == "skill_check":
            # Example: skill check vs DC
            return RulesOutput(
                outcome="success",
                details={
                    "roll": 16,
                    "dc": 15,
                    "skill": modifiers.get("skill_name", "Perception"),
                },
                next_turn_order=[],
            )
        
        elif action_type == "save":
            # Saving throw
            return RulesOutput(
                outcome="failure",
                details={
                    "save_type": modifiers.get("save_type", "Reflex"),
                    "roll": 8,
                    "dc": 15,
                },
                next_turn_order=[],
            )
        
        else:
            return RulesOutput(
                outcome="partial",
                details={"message": "Action type not yet implemented"},
                next_turn_order=[],
            )

    def start_combat(self, participants: list[dict[str, Any]]) -> dict[str, Any]:
        """
        Initialize combat: roll initiative, set up order
        """
        import uuid
        
        # Generate unique combat ID
        self.current_combat_id = f"combat_{uuid.uuid4().hex[:8]}"
        
        # Roll initiative for all participants
        # Simplified: random order for now
        initiative_order = [p["name"] for p in participants]
        
        self.combat_state = CombatState(
            round_number=1,
            initiative_order=initiative_order,
            active_conditions={p["name"]: [] for p in participants},
            hp_totals={p["name"]: p.get("hp", 10) for p in participants},
        )
        
        # Save to Redis with TTL
        self._save_combat_state()
        
        return {
            "combat_id": self.current_combat_id,
            "initiative_order": initiative_order,
            "round": 1,
        }

    def process_combat_round(self) -> list[dict[str, Any]]:
        """
        Process one full combat round (all participants take turns)
        """
        if not self.combat_state:
            return []
        
        actions = []
        for actor in self.combat_state.initiative_order:
            # NPC AI would determine action here
            # For now, placeholder
            actions.append({
                "actor": actor,
                "action": "delays",
                "result": "waiting",
            })
        
        self.combat_state.round_number += 1
        
        # Save updated state
        self._save_combat_state()
        
        return actions


def main() -> None:
    """Start the A2A server"""
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.responses import JSONResponse
    import uvicorn
    
    config = AgentConfig.from_env()
    rules_arbiter = RulesArbiterAgent()
    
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
            actor = payload.get("player_name", "unknown")
            action_type = payload.get("action_type", "generic")
            target = payload.get("target")
            modifiers = payload.get("modifiers", {})
            
            # Adjudicate action
            result = rules_arbiter.adjudicate_action(actor, action_type, target, modifiers)
            
            # Return A2A response
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": body.get("id", 1),
                "result": result.model_dump()
            })
            
        except Exception as e:
            print(f"[Rules] Error: {e}")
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
    
    print(f"[Rules] Starting A2A server on {config.a2a_host}:{config.a2a_port}")
    uvicorn.run(app, host=config.a2a_host, port=config.a2a_port)


if __name__ == "__main__":
    main()
