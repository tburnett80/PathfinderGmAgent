#!/usr/bin/env python3
"""
PostgreSQL client helper for persistent storage.

Used by:
- Orchestrator: session backups
- Intent: character_states with versioning, audit logs
- Lore: metadata for vector chunks
"""

import os
import json
import asyncio
from typing import Any, Optional
from datetime import datetime
import asyncpg


class PostgresClient:
    """
    Async PostgreSQL client wrapper for Pathfinder GM agents.
    
    Tables:
    - sessions: Game sessions with phase/context
    - characters: Character sheets (authoritative)
    - character_history: Audit trail of changes
    - lore_metadata: Source tracking for Qdrant chunks
    """
    
    def __init__(self, url: Optional[str] = None):
        """
        Initialize PostgreSQL connection.
        
        Args:
            url: PostgreSQL URL (default: from POSTGRES_URL env var)
        """
        self.url = url or os.getenv(
            "POSTGRES_URL",
            "postgresql://gm_user:password@localhost:5432/pathfinder_gm"
        )
        self.pool: Optional[asyncpg.Pool] = None
    
    async def connect(self):
        """Create connection pool."""
        if self.pool is None:
            self.pool = await asyncpg.create_pool(
                self.url,
                min_size=2,
                max_size=10,
                command_timeout=30
            )
    
    async def close(self):
        """Close connection pool."""
        if self.pool:
            await self.pool.close()
            self.pool = None
    
    async def initialize_schema(self):
        """Create tables if they don't exist."""
        await self.connect()
        
        async with self.pool.acquire() as conn:
            # Sessions table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW(),
                    game_phase TEXT NOT NULL,
                    scene_context JSONB DEFAULT '{}'
                )
            """)
            
            # Characters table
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS characters (
                    id SERIAL PRIMARY KEY,
                    player_name TEXT UNIQUE NOT NULL,
                    hp_current INTEGER NOT NULL,
                    hp_max INTEGER NOT NULL,
                    spell_slots JSONB DEFAULT '{}',
                    abilities_used JSONB DEFAULT '[]',
                    conditions JSONB DEFAULT '[]',
                    inventory JSONB DEFAULT '{}',
                    position TEXT DEFAULT 'standing',
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
            """)
            
            # Character history (audit trail)
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS character_history (
                    id SERIAL PRIMARY KEY,
                    character_id INTEGER REFERENCES characters(id),
                    change_type TEXT NOT NULL,
                    field_name TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT,
                    changed_by_agent TEXT,
                    timestamp TIMESTAMP DEFAULT NOW()
                )
            """)
            
            # Lore metadata
            await conn.execute("""
                CREATE TABLE IF NOT EXISTS lore_metadata (
                    id SERIAL PRIMARY KEY,
                    source_name TEXT NOT NULL,
                    page_number INTEGER,
                    category TEXT,
                    qdrant_chunk_ids JSONB DEFAULT '[]',
                    ingestion_status TEXT DEFAULT 'pending',
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """)
            
            # Create indexes
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_characters_player ON characters(player_name)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_history_character ON character_history(character_id)")
            await conn.execute("CREATE INDEX IF NOT EXISTS idx_lore_source ON lore_metadata(source_name)")
    
    # Session operations
    
    async def save_session(self, session_id: str, phase: str, context: dict):
        """Save or update session."""
        import json
        await self.connect()
        async with self.pool.acquire() as conn:
            # Encode context as JSON string for JSONB column
            context_json = json.dumps(context)
            await conn.execute("""
                INSERT INTO sessions (id, game_phase, scene_context, updated_at)
                VALUES ($1, $2, $3::jsonb, NOW())
                ON CONFLICT (id) DO UPDATE
                SET game_phase = $2, scene_context = $3::jsonb, updated_at = NOW()
            """, session_id, phase, context_json)
    
    async def get_session(self, session_id: str) -> Optional[dict]:
        """Get session by ID."""
        await self.connect()
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM sessions WHERE id = $1",
                session_id
            )
            if row:
                return dict(row)
            return None
    
    # Character operations
    
    async def save_character(self, char_data: dict) -> int:
        """Save or update character. Returns character ID."""
        await self.connect()
        async with self.pool.acquire() as conn:
            result = await conn.fetchval("""
                INSERT INTO characters (
                    player_name, hp_current, hp_max, spell_slots,
                    abilities_used, conditions, inventory, position, updated_at
                )
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, NOW())
                ON CONFLICT (player_name) DO UPDATE
                SET hp_current = $2, hp_max = $3, spell_slots = $4,
                    abilities_used = $5, conditions = $6, inventory = $7,
                    position = $8, updated_at = NOW()
                RETURNING id
            """,
                char_data["player_name"],
                char_data["hp_current"],
                char_data["hp_max"],
                char_data.get("spell_slots", {}),
                char_data.get("abilities_used", []),
                char_data.get("conditions", []),
                char_data.get("inventory", {}),
                char_data.get("position", "standing")
            )
            return result
    
    async def get_character(self, player_name: str) -> Optional[dict]:
        """Get character by player name."""
        await self.connect()
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM characters WHERE player_name = $1",
                player_name
            )
            if row:
                return dict(row)
            return None
    
    async def log_character_change(
        self,
        character_id: int,
        change_type: str,
        field_name: str,
        old_value: Any,
        new_value: Any,
        changed_by: str
    ):
        """Log character state change to audit trail."""
        await self.connect()
        async with self.pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO character_history (
                    character_id, change_type, field_name,
                    old_value, new_value, changed_by_agent
                )
                VALUES ($1, $2, $3, $4, $5, $6)
            """,
                character_id, change_type, field_name,
                str(old_value), str(new_value), changed_by
            )
    
    # Lore metadata operations
    
    async def save_lore_metadata(self, source: str, page: Optional[int], category: str, chunk_ids: str | list[str]):
        """Save lore ingestion metadata."""
        # Convert single ID to list if needed
        if isinstance(chunk_ids, str):
            chunk_ids = [chunk_ids]
        
        await self.connect()
        async with self.pool.acquire() as conn:
            await conn.execute("""
                INSERT INTO lore_metadata (source_name, page_number, category, qdrant_chunk_ids, ingestion_status)
                VALUES ($1, $2, $3, $4::jsonb, 'completed')
            """, source, page, category, json.dumps(chunk_ids))
    
    async def get_lore_metadata(self, source: str) -> list[dict]:
        """Get all metadata for a source."""
        await self.connect()
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM lore_metadata WHERE source_name = $1",
                source
            )
            return [dict(row) for row in rows]
