#!/usr/bin/env python3
"""
Quick test of the snapshot store and crawler
"""

import asyncio
from services.ingestion.snapshot_store import SnapshotStore
from services.ingestion.crawler import SRDCrawler

def test_snapshot_store():
    """Test basic snapshot store operations"""
    print("Testing SnapshotStore...")
    
    store = SnapshotStore(base_dir="snapshots")
    
    # Test saving
    test_url = "https://www.d20pfsrd.com/magic/all-spells/m/magic-missile/"
    test_html = "<html><body>Magic Missile spell</body></html>"
    
    path = store.save(test_url, test_html, {"content-type": "text/html"}, 200)
    print(f"✓ Saved to: {path}")
    
    # Test loading
    html, metadata = store.load(test_url)
    print(f"✓ Loaded {len(html)} bytes")
    print(f"  URL: {metadata['url']}")
    print(f"  Timestamp: {metadata['timestamp']}")
    
    # Test stats
    stats = store.get_stats()
    print(f"✓ Stats: {stats['total_count']} snapshots, {stats['total_size_mb']} MB")
    
    # Clean up test
    store.delete(test_url)
    print("✓ Test cleanup complete")

async def test_crawler_small():
    """Test crawler with just a few pages"""
    print("\nTesting Crawler (3 pages max)...")
    
    store = SnapshotStore(base_dir="snapshots")
    crawler = SRDCrawler(
        snapshot_store=store,
        max_pages=3,  # Only crawl 3 pages
        delay=1.0
    )
    
    # Crawl a small category
    pages = await crawler.crawl_category("conditions", start_url="https://www.d20pfsrd.com/gamemastering/conditions/")
    
    stats = crawler.get_stats()
    print(f"✓ Crawled {stats['pages_crawled']} pages")
    print(f"✓ Skipped {stats['pages_skipped']} cached pages")
    
    # Show what was saved
    snapshots = store.list_snapshots(category="gamemastering")
    print(f"✓ Found {len(snapshots)} snapshots in gamemastering/")
    for snap in snapshots[:3]:
        print(f"  - {snap['url']}")

if __name__ == "__main__":
    test_snapshot_store()
    asyncio.run(test_crawler_small())
    print("\n✅ All tests passed!")
