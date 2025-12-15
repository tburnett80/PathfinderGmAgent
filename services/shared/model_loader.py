#!/usr/bin/env python3
"""
Model loader for Strands agents.

Provides factory function to create model instances based on STRANDS_BACKEND
environment variable, supporting multiple LLM backends.
"""

import os
from typing import Any


def get_model() -> Any:
    """
    Factory function to get the appropriate Strands model based on backend config.
    
    Supported backends:
    - openai: OpenAI models (GPT-4, GPT-3.5, etc.)
    - anthropic: Anthropic models (Claude)
    - ollama: Local Ollama models
    
    Returns:
        Configured Strands model instance
        
    Raises:
        ValueError: If STRANDS_BACKEND is not recognized
    """
    backend = os.getenv("STRANDS_BACKEND", "openai").lower()
    model_id = os.getenv("LLM_MODEL", "gpt-4")
    
    if backend == "openai":
        from strands.models.openai import OpenAIModel
        return OpenAIModel(
            client_args={
                "api_key": os.getenv("OPENAI_API_KEY"),
            },
            model_id=model_id
        )
    
    elif backend == "anthropic":
        from strands.models.anthropic import AnthropicModel
        return AnthropicModel(
            client_args={
                "api_key": os.getenv("ANTHROPIC_API_KEY"),
            },
            model_id=model_id
        )
    
    elif backend == "ollama":
        from strands.models.ollama import OllamaModel
        ollama_host = os.getenv("OLLAMA_HOST", "http://0.0.0.0:11434")
        return OllamaModel(
            host=ollama_host,
            model_id=model_id
        )
    
    else:
        raise ValueError(
            f"Unknown STRANDS_BACKEND: {backend}. "
            f"Supported values: openai, anthropic, ollama"
        )
