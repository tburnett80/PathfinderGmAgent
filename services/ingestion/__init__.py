"""
Pathfinder SRD Ingestion Pipeline

A pure data processing pipeline (no LLM) for ingesting Pathfinder 1E content.

Pipeline Flow:
    Crawler → HTML Snapshots → Parser → Canonical JSON → Chunker → Qdrant
"""

__version__ = "0.1.0"
