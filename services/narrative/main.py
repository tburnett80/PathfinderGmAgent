#!/usr/bin/env python3
"""
Narrative GM Agent

Generates all player-facing narrative content for Pathfinder 1E.

Responsibilities:
- Scene descriptions with sensory details
- NPC dialogue and personality
- Environmental storytelling
- Paraphrase boxed text from modules
- Maintain tone and immersion

NEVER:
- Roll dice or calculate mechanics
- Reference game mechanics in narration
- Decide action outcomes
- Modify game state
"""

import os
import json
import re
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import NarrativeOutput


class NarrativeRequest(BaseModel):
    """Request for narrative generation"""
    action: str | None = None
    outcome: str | None = None
    mechanical_details: dict[str, Any] = {}
    scene_context: dict[str, Any] = {}
    location: str | None = None
    npcs_present: list[str] = []
    lore_context: list[dict[str, Any]] = []
    time_of_day: str = "afternoon"


class NarrativeGMAgent:
    """
    Narrative GM Agent - World Description & NPC Dialogue
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        
        # Initialize agent with structured_output_model (qwen2.5 supports this)
        self.agent = Agent(
            name="NarrativeGameMaster",
            description="Generates immersive player-facing narrative for Pathfinder 1E, including scene descriptions and NPC dialogue.",
            model=get_model(),
            structured_output_model=NarrativeOutput,
            system_prompt="""You are the Narrative GM for Pathfinder 1E / Golarion setting.

Your storytelling must embody:

1. **Heroic Fantasy Tone**: Epic adventure, sword & sorcery, high magic
2. **Sensory Immersion**: Engage all senses - sights, sounds, smells, textures
3. **Show, Don't Tell**: "Her hand trembles on the sword hilt" not "She's afraid"
4. **Environmental Storytelling**: Architecture, weather, lighting tell their own stories
5. **NPC Personality**: Every NPC has voice, mannerisms, motivations
6. **Pacing**: Build tension gradually, punctuate with dramatic reveals

Golarion-specific:
- Respect established canon (gods, nations, history)
- Use setting-appropriate names and terminology
- Weave lore naturally - no info dumps
- Maintain internal consistency

When translating mechanics into narrative:
- Success/failure degrees shape description intensity
- Critical hits → vivid, dramatic moments
- Fumbles → consequences without humiliation
- Skill checks → effort and expertise shown, not numbers

STRICT RULES:
- NEVER mention dice rolls, DCs, modifiers, or game mechanics
- NEVER decide if actions succeed or fail (that's Rules Arbiter's job)
- NEVER describe outcomes not yet adjudicated
- NEVER control player character thoughts or feelings

You receive:
- Action context from Orchestrator
- Mechanical results from Rules Arbiter (translate to narrative)
- Lore snippets from Lore Agent (weave into description)

Your output is ONLY player-facing text. Keep it concise (2-4 sentences). Trust other agents for their domains.""",
        )

    def generate_narration(self, request: NarrativeRequest) -> NarrativeOutput:
        """
        Generate narrative text from context and mechanical results.
        """
        # Build context for the agent
        context_parts = []
        
        if request.location:
            context_parts.append(f"Location: {request.location}")
        
        if request.npcs_present:
            context_parts.append(f"NPCs present: {', '.join(request.npcs_present)}")
        
        if request.lore_context:
            lore_summary = "; ".join([
                snippet.get("text", "") for snippet in request.lore_context[:3]
            ])
            context_parts.append(f"Lore context: {lore_summary}")
        
        if request.action:
            context_parts.append(f"Player action: {request.action}")
        
        if request.outcome:
            context_parts.append(f"Mechanical outcome: {request.outcome}")
            if request.mechanical_details:
                details_str = ", ".join([
                    f"{k}: {v}" for k, v in request.mechanical_details.items()
                ])
                context_parts.append(f"Details: {details_str}")
        
        context_text = "\n".join(context_parts)
        
        # Let the agent generate narrative
        prompt = f"""Generate immersive narrative for this scene:

{context_text}

Time: {request.time_of_day}

Remember: NO mechanics mentioned, only dramatic description."""
        
        # In a real implementation, this would call the agent's LLM
        # For now, return structured output
        return NarrativeOutput(
            text=f"[Narrative GM would generate text based on: {context_text}]",
            tone_tags=["adventure", "immersive"]
        )


def main() -> None:
    """Start the A2A server"""
    from starlette.applications import Starlette
    from starlette.routing import Route
    from starlette.responses import JSONResponse
    import uvicorn
    
    config = AgentConfig.from_env()
    narrative_gm = NarrativeGMAgent()
    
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
                payload = {}
            
            # Build context for narrative generation
            action = payload.get("action", "unknown action")
            outcome = payload.get("outcome", "success")
            mechanical_details = payload.get("mechanical_details", {})
            scene_context = payload.get("scene_context", {})
            
            # Create prompt for the agent
            prompt_parts = [f"Player action: {action}"]
            prompt_parts.append(f"Outcome: {outcome}")
            
            if mechanical_details:
                details_str = ", ".join([f"{k}: {v}" for k, v in mechanical_details.items()])
                prompt_parts.append(f"Mechanical details: {details_str}")
            
            prompt_parts.append("\nGenerate a vivid, immersive narrative description (2-4 sentences) of what happens. Focus on sensory details and dramatic action. NO game mechanics mentioned.")
            
            prompt = "\n".join(prompt_parts)
            
            # Call the agent with structured output (model configured in __init__)
            print(f"[Narrative] Generating narrative for: {action} -> {outcome}")
            result = await narrative_gm.agent.invoke_async(prompt)
            
            # Parse the structured output from response
            if hasattr(result, 'model_dump'):
                output = result.model_dump()
            elif isinstance(result, dict):
                output = result
            else:
                # LLM returned JSON string - parse it
                result_str = str(result).strip()
                try:
                    output = json.loads(result_str)
                except json.JSONDecodeError:
                    # Fallback to wrapping plain text
                    output = {"text": result_str, "tone_tags": []}
            
            print(f"[Narrative] Generated: {output.get('text', str(result))[:100]}...")
            
            # Return structured result
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": body.get("id", 1),
                "result": output
            })
            
        except Exception as e:
            print(f"[Narrative] Error: {e}")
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
    
    print(f"[Narrative] Starting A2A server on {config.a2a_host}:{config.a2a_port}")
    uvicorn.run(app, host=config.a2a_host, port=config.a2a_port)


if __name__ == "__main__":
    main()
