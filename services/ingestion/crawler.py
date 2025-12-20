#!/usr/bin/env python3
"""
d20pfsrd.com Web Crawler

Fetches HTML pages from d20pfsrd.com and stores them in the snapshot store.
Implements respectful crawling with rate limiting and smart URL filtering.
"""

import asyncio
from typing import Optional, Set
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup

from services.ingestion.snapshot_store import SnapshotStore


class SRDCrawler:
    """
    Crawls d20pfsrd.com content pages and saves to snapshot store.
    """
    
    BASE_URL = "https://www.d20pfsrd.com"
    
    # Content paths to include
    INCLUDE_PATHS = [
        "/classes/",
        "/classes/prestige-classes/",  # Prestige classes (correct path)
        "/classes/core-classes/",  # Core class details
        "/classes/base-classes/",  # Base classes
        "/classes/hybrid-classes/",  # Hybrid classes
        "/classes/alternate-classes/",  # Alternate classes
        "/classes/3rd-party-classes/",  # 3rd party classes
        "archetypes/",  # Archetype subpages (relative path, will match under any class)
        "/feats/",
        "/feats/feat-tree/",  # Comprehensive feat tree with A-Z listings
        "/feats/performance-feats/",  # Performance feats
        "/feats/style-feats/",  # Style feats
        "/feats/teamwork-feats/",  # Teamwork feats
        "/spells/",
        "/magic/",  # Includes spell lists
        "/skills/",
        "/conditions/",
        "/magic-items/",
        "/bestiary/",
    ]
    
    # Patterns to exclude
    EXCLUDE_PATTERNS = [
        # External links
        "paizo.com",
        "wikipedia.org",
        "facebook.com",
        "twitter.com",
        "reddit.com",
        
        # Site features
        "/forums/",
        "/search/",
        "/random/",
        "/generator/",
        "/login/",
        "/register/",
        "/wp-admin/",
        "/wp-login/",
        
        # Media and assets
        "/wp-content/uploads/",
        "/wp-content/themes/",
        ".jpg", ".jpeg", ".png", ".gif", ".pdf", ".zip",
        
        # Navigation and meta
        "/feed/",
        "/tag/",
        "/author/",
        "/category/",
        "?", "#",  # Query strings and anchors
    ]
    
    def __init__(
        self,
        snapshot_store: Optional[SnapshotStore] = None,
        max_pages: int = 10000,
        delay: float = 1.0,
        concurrent_requests: int = 3
    ):
        """
        Initialize crawler.
        
        Args:
            snapshot_store: SnapshotStore instance (creates default if None)
            max_pages: Maximum pages to crawl (safety limit)
            delay: Delay between requests in seconds (1-2 recommended)
            concurrent_requests: Max concurrent HTTP requests
        """
        self.snapshot_store = snapshot_store or SnapshotStore()
        self.max_pages = max_pages
        self.delay = delay
        self.concurrent_requests = concurrent_requests
        
        self.visited_urls: Set[str] = set()
        self.queued_urls: Set[str] = set()
        self.pages_crawled = 0
        self.pages_skipped = 0
    
    # Category to URL mapping (for categories with non-standard paths)
    CATEGORY_URLS = {
        "prestige-classes": "/classes/prestige-classes/",
        "feats": "/feats/feat-tree/",  # Start from comprehensive feat tree
    }
    
    async def crawl_category(self, category: str, start_url: Optional[str] = None) -> int:
        """
        Crawl all pages in a content category.
        
        Args:
            category: Category name (e.g., 'spells', 'classes', 'feats')
            start_url: Starting URL (if None, uses default for category)
        
        Returns:
            Number of pages crawled
        """
        if not start_url:
            # Check for custom URL mapping
            if category in self.CATEGORY_URLS:
                start_url = f"{self.BASE_URL}{self.CATEGORY_URLS[category]}"
            else:
                start_url = f"{self.BASE_URL}/{category}/"
        
        print(f"[Crawler] Starting category: {category} from {start_url}")
        
        # Use proper User-Agent to avoid 410 Gone errors
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        async with aiohttp.ClientSession(headers=headers) as session:
            await self._crawl_recursive(session, start_url, category, depth=0)
        
        print(f"[Crawler] Finished {category}: {self.pages_crawled} pages crawled, {self.pages_skipped} skipped")
        return self.pages_crawled
    
    async def crawl_spells_from_class_lists(self) -> int:
        """
        Specialized crawler for spells.
        Crawls class spell list pages to find all spell detail pages.
        
        Returns:
            Number of spell pages crawled
        """
        print("[Crawler] Starting spell detail crawl from class lists...")
        
        # Class spell list URLs where individual spells are linked
        spell_list_urls = [
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-sorcerer-and-wizard/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-cleric/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-druid/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-bard/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-ranger/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-paladin/",
        ]
        
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        
        async with aiohttp.ClientSession(headers=headers) as session:
            for list_url in spell_list_urls:
                print(f"[Crawler] Crawling spell list: {list_url}")
                await self._crawl_recursive(session, list_url, "spells", depth=0, max_depth=2)
        
        print(f"[Crawler] Finished spell crawl: {self.pages_crawled} pages crawled")
        return self.pages_crawled
    
    async def _crawl_recursive(
        self,
        session: aiohttp.ClientSession,
        url: str,
        category: str,
        depth: int,
        max_depth: int = 3
    ):
        """
        Recursively crawl pages.
        
        Args:
            session: aiohttp session
            url: URL to crawl
            category: Content category
            depth: Current recursion depth
            max_depth: Maximum depth to recurse
        """
        # Safety checks
        if depth > max_depth:
            return
        if self.pages_crawled >= self.max_pages:
            return
        if url in self.visited_urls:
            return
        if not self._is_valid_url(url):
            return
        
        # Check if already in snapshot store
        if self.snapshot_store.exists(url):
            self.pages_skipped += 1
            self.visited_urls.add(url)
            
            # Still need to extract links for recursion
            result = self.snapshot_store.load(url)
            if result:
                html, _ = result
                links = self._extract_links(html, url)
                
                # Recurse into links
                if depth < max_depth:
                    for link in links:
                        await self._crawl_recursive(session, link, category, depth + 1, max_depth)
            return
        
        self.visited_urls.add(url)
        
        # Fetch page
        try:
            await asyncio.sleep(self.delay)  # Rate limiting
            async with session.get(url, timeout=30) as response:
                if response.status != 200:
                    print(f"[Crawler] HTTP {response.status}: {url}")
                    return
                
                html = await response.text()
                headers_dict = dict(response.headers)
                
                # Save to snapshot store
                self.snapshot_store.save(url, html, headers_dict, response.status)
                self.pages_crawled += 1
                
                print(f"[Crawler] [{self.pages_crawled}/{self.max_pages}] {category}: {url}")
                
                # Extract links for recursion
                links = self._extract_links(html, url)
                
                # Recurse into links (limited depth)
                if depth < max_depth:
                    # For spell lists, class pages, and feat category pages, follow more links
                    if 'spell' in url.lower():
                        link_limit = 300
                    elif 'class' in url.lower():
                        link_limit = 200  # More links for class/prestige class pages
                    elif 'feat' in url.lower():
                        link_limit = 500  # Lots of feats in categories
                    else:
                        link_limit = 50
                    
                    for link in links[:link_limit]:
                        await self._crawl_recursive(session, link, category, depth + 1, max_depth)
                
        except asyncio.TimeoutError:
            print(f"[Crawler] Timeout: {url}")
        except Exception as e:
            print(f"[Crawler] Error fetching {url}: {e}")
    
    def _extract_links(self, html: str, base_url: str) -> list[str]:
        """
        Extract valid links from HTML.
        
        Args:
            html: HTML content
            base_url: Base URL for resolving relative links
        
        Returns:
            List of absolute URLs
        """
        try:
            soup = BeautifulSoup(html, 'html.parser')
            
            # Find main content area
            content_div = soup.find('div', class_='article-content')
            if not content_div:
                content_div = soup.find('div', id='article-content')
            if not content_div:
                content_div = soup.find('article')
            if not content_div:
                content_div = soup  # Fallback to entire page
            
            links = []
            for a_tag in content_div.find_all('a', href=True):
                link_url = urljoin(base_url, a_tag['href'])
                if self._is_valid_url(link_url):
                    links.append(link_url)
            
            return links
            
        except Exception as e:
            print(f"[Crawler] Error extracting links from {base_url}: {e}")
            return []
    
    def _is_valid_url(self, url: str) -> bool:
        """
        Check if URL should be crawled.
        
        Args:
            url: URL to check
        
        Returns:
            True if URL is valid for crawling
        """
        # Must be d20pfsrd.com
        if not url.startswith(self.BASE_URL):
            return False
        
        # Check exclude patterns
        for pattern in self.EXCLUDE_PATTERNS:
            if pattern in url:
                return False
        
        # Check include paths (at least one must match)
        for path in self.INCLUDE_PATHS:
            if path in url:
                return True
        
        # If no include path matched, reject
        return False
    
    def get_stats(self) -> dict:
        """
        Get crawling statistics.
        
        Returns:
            Dict with crawl stats
        """
        return {
            "pages_crawled": self.pages_crawled,
            "pages_skipped": self.pages_skipped,
            "urls_visited": len(self.visited_urls),
            "snapshot_stats": self.snapshot_store.get_stats()
        }
