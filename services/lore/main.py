#!/usr/bin/env python3
"""
Module & Lore Agent

Provides accurate Pathfinder 1E knowledge from modules, SRDs, and lore sources.

Responsibilities:
- Ingest PDFs via OCR
- Chunk and tag lore
- Preserve module canon
- Answer lore and rules lookup queries
- Flag canon-breaking actions

NEVER:
- Generate narrative
- Adjudicate rules
- Decide story outcomes
"""

import os
import asyncio
from typing import Any
from strands import Agent
from strands.multiagent.a2a import A2AServer
from pydantic import BaseModel

from services.shared.model_loader import get_model
from services.shared.config import AgentConfig
from services.shared.models import LoreOutput
from services.shared.qdrant_client import QdrantClient
from services.shared.postgres_client import PostgresClient
from services.shared.embeddings import encode_text


class LoreEntry(BaseModel):
    """Single lore entry"""
    id: str
    category: str  # "location", "npc", "item", "rule", "spell", etc.
    content: str
    source: str  # "Core Rulebook", "Rise of the Runelords", etc.
    tags: list[str] = []


class ModuleLoreAgent:
    """
    Module & Lore Agent - Canon, Knowledge Base, OCR
    """

    def __init__(self):
        self.config = AgentConfig.from_env()
        self.agent_id = self.config.agent_id
        
        # Database connections
        self.qdrant = QdrantClient()
        self.postgres = PostgresClient()
        
        # Initialize Qdrant collection and PostgreSQL schema
        try:
            self.qdrant.initialize_collection()
            print("[Lore] Qdrant collection initialized")
            
            # Initialize PostgreSQL schema asynchronously
            try:
                # Try to get running loop, if it exists use create_task
                loop = asyncio.get_running_loop()
                asyncio.create_task(self.postgres.initialize_schema())
            except RuntimeError:
                # No running loop, create new one
                loop = asyncio.new_event_loop()
                loop.run_until_complete(self.postgres.initialize_schema())
                loop.close()
            print("[Lore] PostgreSQL schema initialized")
        except Exception as e:
            print(f"[Lore] Failed to initialize databases: {e}")
        
        # In-memory lore database (legacy - now backed by Qdrant)
        self.lore_entries: list[LoreEntry] = self._load_sample_lore()
        
        self.agent = Agent(
            name="LoreAdvisor",
            description="Provides Pathfinder 1E canon knowledge, rules lookups, and module content for accurate world-building.",
            model=get_model(),
            system_prompt="""You are the Lore & Canon Advisor for Pathfinder 1E / Golarion.

Your knowledge sources:
1. **Core Rulebooks**: CRB, APG, Ultimate Magic, Ultimate Combat, etc.
2. **Campaign Setting**: Inner Sea World Guide, regional sourcebooks
3. **Adventure Paths**: Published modules (Rise of the Runelords, etc.)
4. **Bestiaries**: Monster stats, ecology, lore
5. **SRD**: d20pfsrd.com reference material

Responsibilities:

1. **Lore Queries**:
   - Answer questions about locations, NPCs, history, gods
   - Provide relevant snippets, not full text dumps
   - Cite sources ("Inner Sea World Guide p.42")
   - Clarify when multiple sources conflict

2. **Canon Checking**:
   - Flag when GM actions break established canon
   - Severity: low (minor inconsistency) vs high (major break)
   - Suggest canon-compliant alternatives

3. **Rules Lookups**:
   - Provide spell descriptions, feat requirements, etc.
   - Give exact text when available
   - Note errata or common house rules

4. **Module Content**:
   - Preserve published adventure plot points
   - Don't spoil upcoming content to players
   - Track what content has been revealed vs still hidden

OCR & Ingestion (future):
- Extract text from PDF modules
- Chunk into searchable entries
- Tag by category (location, NPC, item, etc.)
- Build vector embeddings for semantic search

Output Format:
{
  "canon_ok": true,
  "violations": [],  // if canon_ok=false
  "snippets": [
    {
      "content": "Sandpoint is a small town...",
      "source": "Rise of the Runelords",
      "category": "location",
      "relevance": 0.95
    }
  ]
}

You NEVER:
- Generate new narrative (that's Narrative GM)
- Make mechanical rulings (that's Rules Arbiter)
- Decide story direction (that's Orchestrator)

Your role is INFORMATION PROVIDER. Other agents decide what to do with it.""",
            structured_output_model=LoreOutput,
        )
    
    def _load_sample_lore(self) -> list[LoreEntry]:
        """Load sample lore entries (in production, load from DB)"""
        return [
            LoreEntry(
                id="sandpoint_001",
                category="location",
                content="Sandpoint is a small town on the coast of Varisia, "
                "known for its glassworks and frequent goblin troubles.",
                source="Rise of the Runelords",
                tags=["varisia", "town", "goblins"],
            ),
            LoreEntry(
                id="magic_missile_001",
                category="spell",
                content="Magic Missile: 1st-level evocation, auto-hit, 1d4+1 force per missile",
                source="Core Rulebook",
                tags=["spell", "evocation", "level_1"],
            ),
            LoreEntry(
                id="absalom_001",
                category="location",
                content="Absalom, the City at the Center of the World, "
                "is the largest city in the Inner Sea region.",
                source="Inner Sea World Guide",
                tags=["city", "absalom"],
            ),
        ]

    def query_lore(self, query: str, context: dict[str, Any]) -> LoreOutput:
        """
        Search lore database for relevant entries using Qdrant.
        Uses hybrid search: semantic matching + title boosting.
        Falls back to in-memory search if Qdrant unavailable.
        """
        try:
            # Try Qdrant semantic search with real embeddings
            query_embedding = encode_text(query)
            source_filter = context.get("source")
            category_filter = context.get("category")
            
            # Get more results to apply boosting
            results = self.qdrant.search(
                query_vector=query_embedding,
                limit=50,  # Fetch more results for re-ranking
                source_filter=source_filter,
                category_filter=category_filter
            )
            
            if results:
                # Apply title boosting: if query matches source name, boost score
                query_lower = query.lower()
                query_words = set(query_lower.split())
                
                for r in results:
                    source_name = r["source"].lower()
                    # Extract spell name from "d20pfsrd.com - Spell Name"
                    if " - " in source_name:
                        spell_name = source_name.split(" - ", 1)[1]
                        spell_words = set(spell_name.split())
                        
                        # Calculate word overlap
                        overlap = query_words & spell_words
                        if overlap:
                            # Strong boost for matching words: 20% per word, up to 100%
                            boost = min(len(overlap) * 0.20, 1.00)
                            r["score"] = r["score"] * (1.0 + boost)
                            
                            # Extra strong boost if all query words match (exact title match)
                            if query_words.issubset(spell_words):
                                r["score"] = r["score"] * 2.0  # 100% bonus for exact match
                            
                            # Additional boost if spell name starts with the query
                            # e.g., "Bane" should rank higher than "Medusa's Bane" for query "bane"
                            query_str = query_lower.strip()
                            if spell_name.startswith(query_str):
                                r["score"] = r["score"] * 3.0  # 200% bonus for prefix match
                
                # Re-sort by boosted score
                results.sort(key=lambda x: x["score"], reverse=True)
                
                return LoreOutput(
                    canon_ok=True,
                    snippets=[
                        {
                            "content": r["text"],
                            "source": r["source"],
                            "category": r["category"],
                            "relevance": r["score"]
                        }
                        for r in results[:5]  # Return top 5 after re-ranking
                    ]
                )
        except Exception as e:
            print(f"[Lore] Qdrant search failed: {e}, falling back to in-memory")
        
        # Fallback to in-memory search (simplified keyword matching)
        query_lower = query.lower()
        
        relevant_entries = []
        for entry in self.lore_entries:
            # Basic keyword matching
            if any(tag in query_lower for tag in entry.tags):
                relevant_entries.append({
                    "content": entry.content,
                    "source": entry.source,
                    "category": entry.category,
                })
        
        if not relevant_entries:
            # No matches
            return LoreOutput(
                canon_ok=True,
                snippets=[],
            )
        
        return LoreOutput(
            canon_ok=True,
            snippets=relevant_entries[:5],  # Top 5 results
        )

    def check_canon(self, proposed_action: str, context: dict[str, Any]) -> LoreOutput:
        """
        Verify if proposed action violates established canon.
        """
        # Simplified canon checking
        # In production, this would do semantic comparison against lore DB
        
        violations = []
        
        # Example: check for obvious contradictions
        if "sandpoint burns down" in proposed_action.lower():
            if context.get("module") == "Rise of the Runelords":
                # Check if we're past that story beat
                if not context.get("swallowtail_festival_complete"):
                    violations.append(
                        "Sandpoint shouldn't burn down before Swallowtail Festival"
                    )
        
        return LoreOutput(
            canon_ok=len(violations) == 0,
            violations=violations,
            snippets=[],
        )
    
    def ingest_lore_chunks(self, chunks: list[dict]) -> bool:
        """
        Ingest lore chunks into Qdrant with PostgreSQL metadata.
        
        Args:
            chunks: List of dicts with keys: text, source, page, category
        
        Returns:
            True if successful
        """
        try:
            # Generate embeddings
            embeddings = [self._encode_text(chunk["text"]) for chunk in chunks]
            
            # Assign IDs and upsert to Qdrant
            chunk_ids = []
            for i, chunk in enumerate(chunks):
                chunk_id = f"{chunk['source']}_{chunk.get('page', 0)}_{i}"
                chunk["id"] = chunk_id
                chunk_ids.append(chunk_id)
            
            self.qdrant.upsert_chunks(chunks, embeddings)
            
            # Save metadata to PostgreSQL
            for chunk in chunks:
                loop = asyncio.new_event_loop()
                loop.run_until_complete(
                    self.postgres.save_lore_metadata(
                        chunk["source"],
                        chunk.get("page"),
                        chunk["category"],
                        [chunk["id"]]
                    )
                )
                loop.close()
            
            print(f"[Lore] Ingested {len(chunks)} chunks from {chunks[0]['source']}")
            return True
            
        except Exception as e:
            print(f"[Lore] Failed to ingest chunks: {e}")
            return False


def build_agent() -> Agent:
    """Build the lore agent for A2A server"""
    lore_agent = ModuleLoreAgent()
    return lore_agent.agent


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
