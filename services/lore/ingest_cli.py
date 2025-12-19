#!/usr/bin/env python3
"""
CLI tool for SRD ingestion management.

Usage:
    python -m services.lore.ingest_cli crawl --category spells --max-pages 100
    python -m services.lore.ingest_cli crawl --all --max-pages 1000
    python -m services.lore.ingest_cli status
    python -m services.lore.ingest_cli search "fireball spell"
"""

import asyncio
import argparse
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from services.lore.srd_ingestion import SRDCrawler, SRDChunker, ingest_srd_to_database
from services.lore.main import ModuleLoreAgent
from services.shared.qdrant_client import QdrantClient
from services.shared.postgres_client import PostgresClient
from services.shared.embeddings import encode_text


async def crawl_and_ingest(
    category: str | None,
    max_pages: int,
    delay: float,
    chunk_size: int,
    overlap: int
):
    """Crawl SRD and ingest into databases"""
    print(f"[CLI] Initializing crawl...")
    print(f"  Category: {category or 'ALL'}")
    print(f"  Max pages: {max_pages}")
    print(f"  Delay: {delay}s")
    print(f"  Chunk size: {chunk_size} words")
    print(f"  Overlap: {overlap} words")
    
    # Initialize components
    crawler = SRDCrawler(max_pages=max_pages, delay=delay)
    chunker = SRDChunker(chunk_size=chunk_size, overlap=overlap)
    qdrant = QdrantClient()
    postgres = PostgresClient()
    
    # Initialize databases
    try:
        qdrant.initialize_collection()
        await postgres.initialize_schema()
        print("[CLI] Databases initialized")
    except Exception as e:
        print(f"[CLI] Database initialization error: {e}")
        return
    
    # Run ingestion
    try:
        count = await ingest_srd_to_database(
            crawler, chunker, qdrant, postgres, category
        )
        print(f"\n[CLI] ✓ Successfully ingested {count} chunks")
    except Exception as e:
        print(f"\n[CLI] ✗ Ingestion failed: {e}")
        import traceback
        traceback.print_exc()


async def crawl_spells_direct(
    max_pages: int,
    delay: float,
    chunk_size: int,
    overlap: int
):
    """
    Crawl spell detail pages directly from listing pages.
    More reliable than recursive crawling for getting individual spells.
    """
    print(f"[CLI] Initializing direct spell crawl...")
    print(f"  Max pages: {max_pages}")
    print(f"  Delay: {delay}s")
    print(f"  Chunk size: {chunk_size} words")
    print(f"  Overlap: {overlap} words")
    
    # Initialize components
    crawler = SRDCrawler(max_pages=max_pages, delay=delay)
    chunker = SRDChunker(chunk_size=chunk_size, overlap=overlap)
    qdrant = QdrantClient()
    postgres = PostgresClient()
    
    # Initialize databases
    try:
        qdrant.initialize_collection()
        await postgres.initialize_schema()
        print("[CLI] Databases initialized")
    except Exception as e:
        print(f"[CLI] Database initialization error: {e}")
        return
    
    # Crawl spells directly
    import aiohttp
    try:
        # Use proper User-Agent to avoid 410 Gone errors from d20pfsrd.com
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        async with aiohttp.ClientSession(headers=headers) as session:
            spell_pages = await crawler.crawl_spell_details(session)
            print(f"\n[CLI] Crawled {len(spell_pages)} spell pages")
            
            # Chunk and ingest
            total_chunks = 0
            batch_chunks = []
            batch_size = 100
            
            for page in spell_pages:
                page_chunks = chunker.chunk_page(page)
                
                for chunk in page_chunks:
                    batch_chunks.append({
                        "id": chunk.id,
                        "text": chunk.text,
                        "source": chunk.source,
                        "category": chunk.category,
                        "url": chunk.url,
                        "metadata": chunk.metadata
                    })
                    
                    if len(batch_chunks) >= batch_size:
                        # Generate embeddings
                        embeddings = [encode_text(c["text"]) for c in batch_chunks]
                        
                        # Upsert to Qdrant
                        qdrant.upsert_chunks(batch_chunks, embeddings)
                        
                        # Save metadata to PostgreSQL
                        for chunk_data in batch_chunks:
                            await postgres.save_lore_metadata(
                                chunk_data["source"],
                                0,  # page_number
                                chunk_data["category"],
                                [chunk_data["id"]]
                            )
                        
                        total_chunks += len(batch_chunks)
                        print(f"[CLI] Ingested batch: {total_chunks} chunks total")
                        batch_chunks = []
            
            # Process remaining chunks
            if batch_chunks:
                embeddings = [encode_text(c["text"]) for c in batch_chunks]
                qdrant.upsert_chunks(batch_chunks, embeddings)
                
                for chunk_data in batch_chunks:
                    await postgres.save_lore_metadata(
                        chunk_data["source"],
                        0,
                        chunk_data["category"],
                        [chunk_data["id"]]
                    )
                
                total_chunks += len(batch_chunks)
            
            print(f"\n[CLI] ✓ Successfully ingested {total_chunks} spell chunks from {len(spell_pages)} pages")
    
    except Exception as e:
        print(f"\n[CLI] ✗ Direct spell crawl failed: {e}")
        import traceback
        traceback.print_exc()


async def show_status():
    """Show database status"""
    print("[CLI] Database Status")
    print("=" * 60)
    
    qdrant = QdrantClient()
    postgres = PostgresClient()
    
    try:
        # Qdrant status
        collection_info = qdrant.get_collection_info()
        print(f"\nQdrant Collection: {qdrant.collection_name}")
        print(f"  Vectors: {collection_info.get('vectors_count', 0)}")
        print(f"  Indexed: {collection_info.get('indexed_vectors_count', 0)}")
        
        # PostgreSQL status
        await postgres.initialize_schema()
        # Query lore metadata count
        async with postgres.pool.acquire() as conn:
            count = await conn.fetchval("SELECT COUNT(*) FROM lore_metadata")
            print(f"\nPostgreSQL:")
            print(f"  Lore entries: {count}")
        
    except Exception as e:
        print(f"[CLI] Error fetching status: {e}")


async def search_lore(query: str, limit: int = 5, category: str = None):
    """Search the lore database"""
    print(f"[CLI] Searching for: {query}")
    if category:
        print(f"[CLI] Filtered by category: {category}")
    print("=" * 60)
    
    lore_agent = ModuleLoreAgent()
    
    try:
        context = {}
        if category:
            context['category'] = category
        results = lore_agent.query_lore(query, context)
        
        if not results.snippets:
            print("No results found.")
            return
        
        for i, snippet in enumerate(results.snippets[:limit], 1):
            print(f"\n{i}. {snippet.get('source', 'Unknown')}")
            print(f"   Category: {snippet.get('category', 'N/A')}")
            print(f"   Relevance: {snippet.get('relevance', 0.0):.2f}")
            print(f"   Content: {snippet.get('content', '')[:200]}...")
    
    except Exception as e:
        print(f"[CLI] Search error: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Pathfinder SRD Ingestion CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Crawl all spells (max 100 pages)
  python -m services.lore.ingest_cli crawl --category spells --max-pages 100
  
  # Crawl all categories (max 1000 pages)
  python -m services.lore.ingest_cli crawl --all --max-pages 1000
  
  # Check database status
  python -m services.lore.ingest_cli status
  
  # Search ingested content
  python -m services.lore.ingest_cli search "fireball spell"
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Command to run')
    
    # Crawl command
    crawl_parser = subparsers.add_parser('crawl', help='Crawl and ingest SRD content')
    crawl_parser.add_argument(
        '--category',
        choices=['classes', 'races', 'skills', 'feats', 'equipment', 
                 'combat', 'magic', 'spells', 'monsters', 'rules', 'conditions'],
        help='Specific category to crawl'
    )
    crawl_parser.add_argument(
        '--all',
        action='store_true',
        help='Crawl all categories'
    )
    crawl_parser.add_argument(
        '--max-pages',
        type=int,
        default=100,
        help='Maximum pages to crawl (default: 100)'
    )
    crawl_parser.add_argument(
        '--delay',
        type=float,
        default=1.0,
        help='Delay between requests in seconds (default: 1.0)'
    )
    crawl_parser.add_argument(
        '--chunk-size',
        type=int,
        default=500,
        help='Chunk size in words (default: 500)'
    )
    crawl_parser.add_argument(
        '--overlap',
        type=int,
        default=50,
        help='Chunk overlap in words (default: 50)'
    )
    
    # Status command
    subparsers.add_parser('status', help='Show database status')
    
    # Crawl spells directly command (more reliable for individual spells)
    crawl_spells_parser = subparsers.add_parser(
        'crawl-spells-direct',
        help='Crawl spell detail pages directly (more reliable for getting Magic Missile, etc.)'
    )
    crawl_spells_parser.add_argument(
        '--max-pages',
        type=int,
        default=5000,
        help='Maximum spell pages to crawl (default: 5000)'
    )
    crawl_spells_parser.add_argument(
        '--delay',
        type=float,
        default=1.0,
        help='Delay between requests in seconds (default: 1.0)'
    )
    crawl_spells_parser.add_argument(
        '--chunk-size',
        type=int,
        default=500,
        help='Chunk size in words (default: 500)'
    )
    crawl_spells_parser.add_argument(
        '--overlap',
        type=int,
        default=50,
        help='Chunk overlap in words (default: 50)'
    )
    
    # Search command
    search_parser = subparsers.add_parser('search', help='Search ingested content')
    search_parser.add_argument('query', help='Search query')
    search_parser.add_argument(
        '--limit',
        type=int,
        default=5,
        help='Maximum results to return (default: 5)'
    )
    search_parser.add_argument(
        '--category',
        type=str,
        help='Filter by category (spells, classes, feats, etc.)'
    )
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Execute command
    if args.command == 'crawl':
        if not args.all and not args.category:
            print("Error: Must specify either --category or --all")
            sys.exit(1)
        
        category = None if args.all else args.category
        asyncio.run(crawl_and_ingest(
            category=category,
            max_pages=args.max_pages,
            delay=args.delay,
            chunk_size=args.chunk_size,
            overlap=args.overlap
        ))
    
    elif args.command == 'crawl-spells-direct':
        asyncio.run(crawl_spells_direct(
            max_pages=args.max_pages,
            delay=args.delay,
            chunk_size=args.chunk_size,
            overlap=args.overlap
        ))
    
    elif args.command == 'status':
        asyncio.run(show_status())
    
    elif args.command == 'search':
        asyncio.run(search_lore(args.query, args.limit, getattr(args, 'category', None)))


if __name__ == "__main__":
    main()
