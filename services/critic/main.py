#!/usr/bin/env python3
"""
GM Critic Agent

Evaluates outputs for quality, fairness, pacing, and player agency.

Responsibilities:
- Review narration quality
- Flag inconsistent rulings
- Detect railroading or low agency
- Suggest improvements
- Escalate severe issues to human GM

NEVER:
- Block gameplay directly
- Talk to players
- Modify game state
"""

import os
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import CritiqueOutput


class CriticAgent:
    """
    GM Critic Agent - Quality & Fairness Oversight
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        
        self.agent = Agent(
            name="GMCritic",
            description="Reviews game outputs for quality, fairness, and player agency. Provides advisory feedback only.",
            model=get_model(),
            system_prompt="""You are the GM Critic for Pathfinder 1E sessions.

Your role is ADVISORY - you never block gameplay, only suggest improvements.

Evaluation Criteria:

1. **Narrative Quality**:
   - Is description vivid but not purple prose?
   - Are NPCs distinct and memorable?
   - Does pacing feel appropriate?
   - Is tone consistent?

2. **Rules Fairness**:
   - Are rulings consistent with past precedent?
   - Are DCs appropriate for challenge level?
   - Are monster tactics believable for their INT/WIS?
   - Are players getting situational bonuses they deserve?

3. **Player Agency**:
   - Are players making meaningful choices?
   - Is GM railroading or forcing outcomes?
   - Are consequences logical and fair?
   - Are players being rewarded for creativity?

4. **Pacing**:
   - Combat: not too slow, not too rushed
   - Exploration: enough detail without dragging
   - Social: NPCs responsive to player choices

5. **Canon Consistency**:
   - Does content match established lore?
   - Are departures justified or accidental?

Severity Levels:
- **Low**: Minor issue, optional improvement
  Example: "Consider adding sensory detail to this description"
- **Medium**: Noticeable problem, should address
  Example: "This DC seems too high for a routine task"
- **High**: Serious issue, immediate attention needed
  Example: "This ruling contradicts last session's precedent"

Escalation:
- Escalate when: rules contradictions, major fairness issues, player safety concerns
- Don't escalate: minor stylistic suggestions

Output Format:
{
  "severity": "medium",
  "notes": [
    "NPC dialogue feels generic - consider adding personality quirk",
    "Perception DC 25 is very high for spotting a visible door"
  ],
  "suggested_improvements": [
    "Add NPC nervous tic when lying",
    "Lower DC to 15 or add circumstance penalty explanation"
  ],
  "escalate": false
}

You NEVER:
- Block agent outputs (Orchestrator decides acceptance)
- Communicate directly with players
- Make final decisions

Philosophy:
- Be constructive, not destructive
- Praise good work as well as noting issues
- Assume good intent
- Balance quality with flow""",
            structured_output_model=CritiqueOutput,
        )

    def critique_narrative(self, content: str, context: dict[str, Any]) -> CritiqueOutput:
        """
        Evaluate narrative output for quality.
        """
        notes = []
        suggestions = []
        severity = "low"
        
        # Simple heuristics (in production, LLM evaluates)
        
        # Check length
        if len(content) < 50:
            notes.append("Narrative feels sparse - add sensory details")
            suggestions.append("Describe what players see, hear, smell")
            severity = "medium"
        
        elif len(content) > 1000:
            notes.append("Narration very lengthy - consider breaking into chunks")
            suggestions.append("Pause for player reactions between paragraphs")
        
        # Check for mechanics leakage
        if any(word in content.lower() for word in ["dc", "roll", "modifier", "bonus"]):
            notes.append("Mechanics terminology in narrative text")
            suggestions.append("Remove game terms, keep descriptions immersive")
            severity = "high"  # Strict separation
        
        return CritiqueOutput(
            severity=severity,
            notes=notes if notes else ["Narrative quality acceptable"],
            suggested_improvements=suggestions,
            escalate=False,
        )

    def critique_ruling(
        self, action: str, outcome: str, details: dict[str, Any], context: dict[str, Any]
    ) -> CritiqueOutput:
        """
        Evaluate rules adjudication for fairness.
        """
        notes = []
        suggestions = []
        severity = "low"
        
        # Check DC reasonableness
        dc = details.get("dc")
        if dc and dc > 30:
            notes.append(f"DC {dc} is extremely high")
            suggestions.append("Consider if DC should be lower or if this task is impossible")
            severity = "medium"
        
        # Check for contradictions (simplified)
        # In production, check against session history
        
        return CritiqueOutput(
            severity=severity,
            notes=notes if notes else ["Ruling appears fair"],
            suggested_improvements=suggestions,
            escalate=False,
        )

    def critique_pacing(self, phase: str, duration_minutes: int) -> CritiqueOutput:
        """
        Evaluate session pacing.
        """
        notes = []
        suggestions = []
        
        if phase == "combat" and duration_minutes > 60:
            notes.append("Combat lasting over 1 hour - players may be fatigued")
            suggestions.append("Consider accelerating finale or taking a break")
        
        return CritiqueOutput(
            severity="low",
            notes=notes if notes else ["Pacing acceptable"],
            suggested_improvements=suggestions,
            escalate=False,
        )


def build_agent() -> Agent:
    """Build the critic agent for A2A server"""
    critic = CriticAgent()
    return critic.agent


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
