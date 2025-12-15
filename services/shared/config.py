#!/usr/bin/env python3
"""
Configuration management for Pathfinder GM Agents.

Loads settings from environment variables to make agent behavior config-driven.
"""

from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv
from typing import Dict


@dataclass
class AgentConfig:
    """Configuration for an agent."""
    
    agent_name: str
    agent_description: str
    a2a_host: str
    a2a_port: int
    agent_id: str
    foundry_url: str
    foundry_token: str
    api_key: str
    model_id: str
    backend: str
    anthropic_api_key: str
    ollama_host: str
    agent_addresses: Dict[str, str]  # Maps agent names to URLs
    
    @classmethod
    def from_env(cls) -> AgentConfig:
        """Load configuration from environment variables."""
        
        # Try to load .env if it exists
        env_path = Path(__file__).parent.parent.parent / ".env"
        if env_path.exists():
            load_dotenv(env_path)
        
        return cls(
            agent_name=os.getenv("AGENT_NAME", "unknown"),
            agent_description=os.getenv("AGENT_DESCRIPTION", ""),
            a2a_host=os.getenv("A2A_HOST", "0.0.0.0"),
            a2a_port=int(os.getenv("A2A_PORT", "9000")),
            agent_id=os.getenv("A2A_AGENT_ID", "unknown"),
            foundry_url=os.getenv("FOUNDRY_API_URL", "http://foundry_bridge:9000/"),
            foundry_token=os.getenv("FOUNDRY_API_TOKEN", ""),
            api_key=os.getenv("OPENAI_API_KEY", ""),
            model_id=os.getenv("LLM_MODEL", "gpt-4"),
            backend=os.getenv("STRANDS_BACKEND", "openai").lower(),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            ollama_host=os.getenv("OLLAMA_HOST", "http://0.0.0.0:11434"),
            agent_addresses={
                # Parse AGENT_* environment variables into agent address map
                # AGENT_NARRATIVE -> narrative: http://narrative:9000/
                key[6:].lower(): value
                for key, value in os.environ.items()
                if key.startswith("AGENT_") and key != "AGENT_NAME"
            }
        )
