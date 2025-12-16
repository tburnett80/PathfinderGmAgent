#!/usr/bin/env python3
"""
Redis client helper for hot state storage.

Used by:
- Orchestrator: game_phase, scene_context
- Rules: combat_state (with TTL)
- Intent: character_state cache (with TTL)
"""

import json
import os
from typing import Any, Optional
from redis import Redis
from redis.exceptions import RedisError


class RedisClient:
    """
    Redis client wrapper for Pathfinder GM agents.
    
    Key naming convention:
    - session:{session_id}:phase
    - session:{session_id}:context
    - combat:{combat_id}:state
    - character:{char_name}:state
    """
    
    def __init__(self, url: Optional[str] = None):
        """
        Initialize Redis connection.
        
        Args:
            url: Redis URL (default: from REDIS_URL env var)
        """
        redis_url = url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.client = Redis.from_url(redis_url, decode_responses=True)
        
    def get_json(self, key: str) -> Optional[dict]:
        """
        Get JSON value from Redis.
        
        Args:
            key: Redis key
            
        Returns:
            Parsed JSON dict or None if not found
        """
        try:
            value = self.client.get(key)
            if value:
                return json.loads(value)
            return None
        except (RedisError, json.JSONDecodeError) as e:
            print(f"Redis get error for {key}: {e}")
            return None
    
    def set_json(self, key: str, value: dict, ttl: Optional[int] = None) -> bool:
        """
        Set JSON value in Redis.
        
        Args:
            key: Redis key
            value: Dict to serialize as JSON
            ttl: Time to live in seconds (optional)
            
        Returns:
            True if successful
        """
        try:
            json_str = json.dumps(value)
            if ttl:
                self.client.setex(key, ttl, json_str)
            else:
                self.client.set(key, json_str)
            return True
        except (RedisError, TypeError) as e:
            print(f"Redis set error for {key}: {e}")
            return False
    
    def delete(self, key: str) -> bool:
        """Delete key from Redis."""
        try:
            self.client.delete(key)
            return True
        except RedisError as e:
            print(f"Redis delete error for {key}: {e}")
            return False
    
    def exists(self, key: str) -> bool:
        """Check if key exists."""
        try:
            return bool(self.client.exists(key))
        except RedisError:
            return False
    
    def ping(self) -> bool:
        """Check Redis connection."""
        try:
            return self.client.ping()
        except RedisError:
            return False


# Convenience functions for common patterns

def get_session_phase(session_id: str, redis: Optional[RedisClient] = None) -> Optional[str]:
    """Get current game phase for session."""
    if redis is None:
        redis = RedisClient()
    data = redis.get_json(f"session:{session_id}:phase")
    return data.get("phase") if data else None


def set_session_phase(session_id: str, phase: str, redis: Optional[RedisClient] = None) -> bool:
    """Set game phase for session."""
    if redis is None:
        redis = RedisClient()
    return redis.set_json(f"session:{session_id}:phase", {"phase": phase})


def get_combat_state(combat_id: str, redis: Optional[RedisClient] = None) -> Optional[dict]:
    """Get combat state (returns None if expired)."""
    if redis is None:
        redis = RedisClient()
    return redis.get_json(f"combat:{combat_id}:state")


def set_combat_state(
    combat_id: str, state: dict, ttl: int = 86400, redis: Optional[RedisClient] = None
) -> bool:
    """
    Set combat state with TTL.
    
    Args:
        combat_id: Unique combat identifier
        state: Combat state dict
        ttl: Time to live in seconds (default: 24 hours)
    """
    if redis is None:
        redis = RedisClient()
    return redis.set_json(f"combat:{combat_id}:state", state, ttl=ttl)


def get_character_cache(char_name: str, redis: Optional[RedisClient] = None) -> Optional[dict]:
    """Get cached character state."""
    if redis is None:
        redis = RedisClient()
    return redis.get_json(f"character:{char_name}:state")


def set_character_cache(
    char_name: str, state: dict, ttl: int = 3600, redis: Optional[RedisClient] = None
) -> bool:
    """
    Cache character state.
    
    Args:
        char_name: Character name
        state: Character state dict
        ttl: Time to live in seconds (default: 1 hour)
    """
    if redis is None:
        redis = RedisClient()
    return redis.set_json(f"character:{char_name}:state", state, ttl=ttl)
