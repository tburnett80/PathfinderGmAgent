#!/usr/bin/env python3
"""
Qdrant client helper for vector search.

Used by:
- Lore: Semantic search over module content
"""

import os
from typing import Any, Optional
from qdrant_client import QdrantClient as QdrantClientSDK
from qdrant_client.models import Distance, VectorParams, PointStruct, Filter, FieldCondition, MatchValue


class QdrantClient:
    """
    Qdrant client wrapper for Pathfinder GM lore search.
    
    Collection: pathfinder_lore
    """
    
    def __init__(self, url: Optional[str] = None):
        """
        Initialize Qdrant connection.
        
        Args:
            url: Qdrant URL (default: from QDRANT_URL env var)
        """
        qdrant_url = url or os.getenv("QDRANT_URL", "http://localhost:6333")
        self.client = QdrantClientSDK(url=qdrant_url)
        self.collection_name = "pathfinder_lore"
    
    def initialize_collection(self, vector_size: int = 384):
        """
        Create collection if it doesn't exist.
        
        Args:
            vector_size: Embedding dimension (384 for all-MiniLM-L6-v2)
        """
        try:
            self.client.get_collection(self.collection_name)
        except Exception:
            # Collection doesn't exist, create it
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=vector_size,
                    distance=Distance.COSINE
                )
            )
    
    def upsert_chunks(self, chunks: list[dict], embeddings: list[list[float]]):
        """
        Insert or update lore chunks.
        
        Args:
            chunks: List of dicts with keys: id, text, source, page, category
            embeddings: Corresponding embedding vectors
        """
        points = []
        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            points.append(PointStruct(
                id=chunk.get("id", i),
                vector=embedding,
                payload={
                    "text": chunk["text"],
                    "source": chunk.get("source", "unknown"),
                    "page": chunk.get("page"),
                    "category": chunk.get("category", "general"),
                    "tags": chunk.get("tags", [])
                }
            ))
        
        self.client.upsert(
            collection_name=self.collection_name,
            points=points
        )
    
    def search(
        self,
        query_vector: list[float],
        limit: int = 5,
        source_filter: Optional[str] = None,
        category_filter: Optional[str] = None
    ) -> list[dict]:
        """
        Semantic search for lore chunks.
        
        Args:
            query_vector: Query embedding
            limit: Number of results
            source_filter: Filter by source name (optional)
            category_filter: Filter by category (optional)
            
        Returns:
            List of matching chunks with scores
        """
        query_filter = None
        
        # Build filter if needed
        if source_filter or category_filter:
            conditions = []
            if source_filter:
                conditions.append(
                    FieldCondition(key="source", match=MatchValue(value=source_filter))
                )
            if category_filter:
                conditions.append(
                    FieldCondition(key="category", match=MatchValue(value=category_filter))
                )
            query_filter = Filter(must=conditions)
        
        # Use query_points instead of search (API changed in recent versions)
        results = self.client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=query_filter,
            limit=limit,
            with_payload=True,
        )
        
        # Extract results from response
        matches = []
        if hasattr(results, 'points'):
            for point in results.points:
                payload = point.payload or {}
                matches.append({
                    "id": str(point.id),
                    "score": point.score,
                    "text": payload.get("text", ""),
                    "source": payload.get("source", ""),
                    "category": payload.get("category", ""),
                    "page": payload.get("page"),
                })
        
        return matches
    
    def count_chunks(self, source: Optional[str] = None) -> int:
        """
        Count total chunks (optionally filtered by source).
        
        Args:
            source: Filter by source name (optional)
            
        Returns:
            Number of chunks
        """
        count_filter = None
        if source:
            count_filter = Filter(
                must=[FieldCondition(key="source", match=MatchValue(value=source))]
            )
        
        result = self.client.count(
            collection_name=self.collection_name,
            count_filter=count_filter
        )
        return result.count
    
    def delete_by_source(self, source: str):
        """Delete all chunks from a specific source."""
        self.client.delete(
            collection_name=self.collection_name,
            points_selector=Filter(
                must=[FieldCondition(key="source", match=MatchValue(value=source))]
            )
        )
    
    def get_collection_info(self) -> dict[str, Any]:
        """
        Get collection statistics and info.
        
        Returns:
            Dict with collection info (vectors_count, indexed_vectors_count, etc.)
        """
        try:
            collection_info = self.client.get_collection(self.collection_name)
            # Handle both old and new Qdrant API versions
            points_count = getattr(collection_info, 'points_count', 0)
            if hasattr(collection_info, 'vectors_count'):
                vectors_count = collection_info.vectors_count
            else:
                vectors_count = points_count  # Fallback
            
            return {
                "vectors_count": vectors_count,
                "indexed_vectors_count": getattr(collection_info, 'indexed_vectors_count', vectors_count),
                "points_count": points_count,
                "status": str(collection_info.status) if hasattr(collection_info, 'status') else 'unknown',
            }
        except Exception as e:
            print(f"[Qdrant] Error getting collection info: {e}")
            return {"vectors_count": 0, "indexed_vectors_count": 0, "points_count": 0}
