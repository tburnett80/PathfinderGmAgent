#!/usr/bin/env python3
"""
Ingestion Pipeline CLI

Command-line interface for crawling, parsing, and indexing Pathfinder content.
"""

import asyncio
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))

from services.ingestion.crawler import SRDCrawler
from services.ingestion.snapshot_store import SnapshotStore


def cmd_crawl(args):
    """Crawl d20pfsrd.com content"""
    store = SnapshotStore(base_dir=args.snapshot_dir)
    crawler = SRDCrawler(
        snapshot_store=store,
        max_pages=args.max_pages,
        delay=args.delay
    )
    
    if args.category == "spells":
        # Use specialized spell crawler
        pages = asyncio.run(crawler.crawl_spells_from_class_lists())
    else:
        # Generic category crawl
        pages = asyncio.run(crawler.crawl_category(args.category))
    
    # Show stats
    stats = crawler.get_stats()
    print("\n" + "="*60)
    print("CRAWL SUMMARY")
    print("="*60)
    print(f"Pages crawled (new):  {stats['pages_crawled']}")
    print(f"Pages skipped (cached): {stats['pages_skipped']}")
    print(f"Total snapshots:      {stats['snapshot_stats']['total_count']}")
    print(f"Total size:           {stats['snapshot_stats']['total_size_mb']} MB")
    print(f"Categories:           {stats['snapshot_stats']['categories']}")


def cmd_status(args):
    """Show snapshot store statistics"""
    store = SnapshotStore(base_dir=args.snapshot_dir)
    stats = store.get_stats()
    
    print("\n" + "="*60)
    print("SNAPSHOT STORE STATUS")
    print("="*60)
    print(f"Total snapshots:  {stats['total_count']}")
    print(f"Total size:       {stats['total_size_mb']} MB")
    print(f"Oldest snapshot:  {stats['oldest']}")
    print(f"Newest snapshot:  {stats['newest']}")
    print("\nCategories:")
    for category, count in sorted(stats['categories'].items()):
        print(f"  {category:20s} {count:6d} pages")


def cmd_clear(args):
    """Clear snapshots for a category"""
    store = SnapshotStore(base_dir=args.snapshot_dir)
    
    if not args.yes:
        response = input(f"Delete all snapshots in '{args.category}'? [y/N]: ")
        if response.lower() != 'y':
            print("Cancelled")
            return
    
    count = store.clear_category(args.category)
    print(f"Deleted {count} snapshots from {args.category}")


def main():
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Pathfinder SRD Ingestion Pipeline"
    )
    parser.add_argument(
        "--snapshot-dir",
        default="snapshots",
        help="Snapshot storage directory (default: snapshots)"
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Commands')
    
    # Crawl command
    crawl_parser = subparsers.add_parser('crawl', help='Crawl d20pfsrd.com')
    crawl_parser.add_argument(
        'category',
        choices=['spells', 'classes', 'prestige-classes', 'feats', 'skills', 'conditions', 'magic-items', 'bestiary'],
        help='Content category to crawl'
    )
    crawl_parser.add_argument(
        '--max-pages',
        type=int,
        default=5000,
        help='Maximum pages to crawl (default: 5000)'
    )
    crawl_parser.add_argument(
        '--delay',
        type=float,
        default=1.0,
        help='Delay between requests in seconds (default: 1.0)'
    )
    
    # Status command
    status_parser = subparsers.add_parser('status', help='Show snapshot statistics')
    
    # Clear command
    clear_parser = subparsers.add_parser('clear', help='Clear snapshots for category')
    clear_parser.add_argument('category', help='Category to clear')
    clear_parser.add_argument('-y', '--yes', action='store_true', help='Skip confirmation')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    if args.command == 'crawl':
        cmd_crawl(args)
    elif args.command == 'status':
        cmd_status(args)
    elif args.command == 'clear':
        cmd_clear(args)


if __name__ == "__main__":
    main()
