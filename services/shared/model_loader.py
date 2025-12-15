#!/usr/bin/env python3
"""
Model loader for Strands agents.

Provides factory function to create model instances based on configuration,
supporting multiple LLM backends.
"""

from typing import Any

from services.shared.config import AgentConfig


def get_model(config: AgentConfig | None = None) -> Any:
    """
    Factory function to get the appropriate Strands model based on backend config.
    
    Args:
        config: Optional AgentConfig instance. If not provided, loads from environment.
    
    Supported backends:
    - openai: OpenAI models (GPT-4, GPT-3.5, etc.)
    - anthropic: Anthropic models (Claude)
    - ollama: Local Ollama models
    
    Returns:
        Configured Strands model instance
        
    Raises:
        ValueError: If backend is not recognized
    """
    if config is None:
        config = AgentConfig.from_env()
    
    backend = config.backend.lower()
    model_id = config.model_id
    
    if backend == "openai":
        from strands.models.openai import OpenAIModel
        return OpenAIModel(
            client_args={
                "api_key": config.api_key,
            },
            model_id=model_id
        )
    
    elif backend == "anthropic":
        from strands.models.anthropic import AnthropicModel
        return AnthropicModel(
            client_args={
                "api_key": config.anthropic_api_key,
            },
            model_id=model_id
        )
    
    elif backend == "ollama":
        from strands.models.ollama import OllamaModel
        return OllamaModel(
            host=config.ollama_host,
            model_id=model_id
        )
    
    else:
        raise ValueError(
            f"Unknown STRANDS_BACKEND: {backend}. "
            f"Supported values: openai, anthropic, ollama"
        )
