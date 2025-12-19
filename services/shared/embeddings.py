#!/usr/bin/env python3
"""
Shared embedding utilities for semantic vector search.

Uses fastembed for high-quality semantic embeddings with minimal dependencies.
Much faster and smaller than sentence-transformers (50MB vs 2GB).
"""

from typing import Optional
from functools import lru_cache


_model_cache: Optional[any] = None


@lru_cache(maxsize=1)
def get_embedding_model():
    """
    Get or create the embedding model (singleton pattern).
    Uses FastEmbed with BAAI/bge-small-en-v1.5: fast, 384-dim, excellent quality.
    """
    global _model_cache
    if _model_cache is None:
        try:
            from fastembed import TextEmbedding
            print("[Embeddings] Loading fastembed model: BAAI/bge-small-en-v1.5")
            _model_cache = TextEmbedding(model_name="BAAI/bge-small-en-v1.5")
            print("[Embeddings] Model loaded successfully")
        except ImportError:
            print("[Embeddings] WARNING: fastembed not installed, using dummy embeddings")
            _model_cache = None
    return _model_cache


def encode_text(text: str) -> list[float]:
    """
    Generate semantic embedding vector for text.
    
    Args:
        text: Text to embed
    
    Returns:
        384-dimensional embedding vector
    """
    model = get_embedding_model()
    
    if model is not None:
        # Real semantic embeddings with fastembed
        # Returns generator, take first result
        embeddings = list(model.embed([text]))
        if embeddings:
            return embeddings[0].tolist()
    
    # Fallback to dummy embeddings if fastembed not available
    import hashlib
    hash_val = int(hashlib.md5(text.encode()).hexdigest(), 16)
    return [(hash_val >> i) % 100 / 100.0 for i in range(384)]


def encode_batch(texts: list[str]) -> list[list[float]]:
    """
    Generate embeddings for multiple texts efficiently.
    
    Args:
        texts: List of texts to embed
    
    Returns:
        List of 384-dimensional embedding vectors
    """
    model = get_embedding_model()
    
    if model is not None:
        # Batch encoding with fastembed
        embeddings = list(model.embed(texts))
        return [emb.tolist() for emb in embeddings]
    else:
        # Fallback: encode individually
        return [encode_text(text) for text in texts]
