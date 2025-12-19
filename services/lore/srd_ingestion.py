#!/usr/bin/env python3
"""
Pathfinder 1E SRD Ingestion System

Crawls d20pfsrd.com, parses content, chunks it appropriately,
and stores in Qdrant vector database with PostgreSQL metadata.
"""

import asyncio
import hashlib
import re
from typing import Any, Optional
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import aiohttp
from bs4 import BeautifulSoup

# Import shared embedding function
from services.shared.embeddings import encode_text


@dataclass
class SRDPage:
    """Represents a single SRD page"""
    url: str
    title: str
    category: str
    content: str
    links: list[str]
    raw_html: str


@dataclass
class SRDChunk:
    """A semantic chunk of SRD content"""
    id: str
    text: str
    source: str
    url: str
    category: str
    subcategory: Optional[str]
    page: int
    metadata: dict[str, Any]


class SRDCrawler:
    """
    Crawls d20pfsrd.com and extracts Pathfinder 1E content.
    """
    
    BASE_URL = "https://www.d20pfsrd.com"
    
    # Core categories to crawl
    CATEGORIES = {
        "classes": "/classes",
        "races": "/races",
        "skills": "/skills",
        "feats": "/feats",
        "equipment": "/equipment",
        "combat": "/gamemastering/combat",
        "magic": "/magic",
        "spells": "/magic/all-spells",
        "monsters": "/bestiary",
        "rules": "/basics-ability-scores",
        "conditions": "/gamemastering/conditions",
    }
    
    def __init__(self, max_pages: int = 1000, delay: float = 1.0):
        """
        Args:
            max_pages: Maximum pages to crawl (safety limit)
            delay: Delay between requests (be respectful)
        """
        self.max_pages = max_pages
        self.delay = delay
        self.visited_urls: set[str] = set()
        self.pages: list[SRDPage] = []
        
    async def crawl(self, start_category: Optional[str] = None) -> list[SRDPage]:
        """
        Crawl SRD starting from a category or all categories.
        
        Args:
            start_category: Specific category to crawl, or None for all
        
        Returns:
            List of crawled pages
        """
        if start_category:
            categories = {start_category: self.CATEGORIES.get(start_category, "/")}
        else:
            categories = self.CATEGORIES
        
        # Use proper User-Agent to avoid 410 Gone errors
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        async with aiohttp.ClientSession(headers=headers) as session:
            for cat_name, cat_path in categories.items():
                print(f"[SRD Crawler] Starting category: {cat_name}")
                start_url = urljoin(self.BASE_URL, cat_path)
                await self._crawl_recursive(session, start_url, cat_name, depth=0)
                
                if len(self.pages) >= self.max_pages:
                    print(f"[SRD Crawler] Reached max pages limit ({self.max_pages})")
                    break
        
        print(f"[SRD Crawler] Crawled {len(self.pages)} pages")
        return self.pages
    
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
        if len(self.pages) >= self.max_pages:
            return
        if url in self.visited_urls:
            return
        if not url.startswith(self.BASE_URL):
            return
        
        self.visited_urls.add(url)
        
        # Fetch page
        try:
            await asyncio.sleep(self.delay)  # Be respectful
            async with session.get(url, timeout=30) as response:
                if response.status != 200:
                    print(f"[SRD Crawler] Failed to fetch {url}: HTTP {response.status}")
                    return
                
                html = await response.text()
        except Exception as e:
            print(f"[SRD Crawler] Error fetching {url}: {e}")
            return
        
        # Parse page
        try:
            soup = BeautifulSoup(html, 'html.parser')
            
            # Extract title
            title = soup.find('h1')
            title_text = title.get_text().strip() if title else "Unknown"
            
            # Extract main content (d20pfsrd uses specific divs)
            content_div = soup.find('div', class_='article-content')
            if not content_div:
                content_div = soup.find('div', id='article-content')
            if not content_div:
                content_div = soup.find('article')
            
            if not content_div:
                print(f"[SRD Crawler] No content found on {url}")
                return
            
            # Extract text content
            content_text = self._extract_text(content_div)
            
            # Extract links for further crawling
            links = []
            for a_tag in content_div.find_all('a', href=True):
                link_url = urljoin(url, a_tag['href'])
                if self._is_valid_srd_link(link_url, category):
                    links.append(link_url)
            
            # Create page object
            page = SRDPage(
                url=url,
                title=title_text,
                category=category,
                content=content_text,
                links=links,
                raw_html=str(content_div)
            )
            self.pages.append(page)
            
            print(f"[SRD Crawler] [{len(self.pages)}/{self.max_pages}] {category}: {title_text}")
            
            # Recurse into links (limited depth)
            if depth < max_depth:
                # For spell lists, follow more links to get individual spells
                # For other categories, limit to prevent exponential explosion
                link_limit = 200 if 'spell' in url.lower() else 20
                for link in links[:link_limit]:
                    await self._crawl_recursive(session, link, category, depth + 1, max_depth)
            
        except Exception as e:
            print(f"[SRD Crawler] Error parsing {url}: {e}")
    
    def _extract_text(self, soup) -> str:
        """
        Extract clean text from BeautifulSoup element.
        Preserves structure with section headers.
        """
        # Remove breadcrumbs (d20pfsrd navigation)
        breadcrumbs = soup.find('div', class_='breadcrumbs')
        if breadcrumbs:
            breadcrumbs.decompose()
        
        # Remove script and style tags
        for script in soup(["script", "style"]):
            script.decompose()
        
        # Get text with newlines preserved
        text = soup.get_text(separator="\n")
        
        # Clean up whitespace
        lines = [line.strip() for line in text.splitlines()]
        lines = [line for line in lines if line]  # Remove empty lines
        
        return "\n".join(lines)
    
    def _is_valid_srd_link(self, url: str, category: str | None = None) -> bool:
        """
        Check if URL is a valid SRD link to follow.
        If category is provided, only follow links within the same category path.
        """
        if not url.startswith(self.BASE_URL):
            return False
        
        # Skip external links, images, PDFs, etc.
        excluded_patterns = [
            '/wp-content/',
            '/wp-admin/',
            '.jpg', '.jpeg', '.png', '.gif', '.pdf',
            '/feed/', '/tag/', '/author/',
            '?', '#'  # Skip query strings and anchors for now
        ]
        
        if any(pattern in url for pattern in excluded_patterns):
            return False
        
        # If category is specified, enforce staying within category path
        if category and category in self.CATEGORIES:
            category_path = self.CATEGORIES[category]
            
            # For categories with clear path boundaries, enforce them strictly
            # This prevents spell crawls from wandering into /classes/, /races/, etc.
            if category_path and category_path != '/':
                # Check if URL is within the category path
                if category_path in url:
                    return True
                
                # Block URLs that clearly belong to other categories
                other_category_paths = [
                    path for cat, path in self.CATEGORIES.items()
                    if cat != category and path and path != '/' and len(path) > 3
                ]
                for other_path in other_category_paths:
                    if other_path in url:
                        # Debug: log when blocking cross-category links
                        if category == 'spells' and ('/classes/' in url or '/races/' in url):
                            print(f"[SRD Crawler] BLOCKED cross-category link: {url} (contains {other_path}, expected {category_path})")
                        return False
                
                # If we got here, URL doesn't contain category path OR other paths
                # This might be a generic page - allow it
                return True
        
        return True
    
    async def crawl_spell_details(self, session: aiohttp.ClientSession) -> list[SRDPage]:
        """
        Specialized spell crawler that extracts spell links from class spell list pages.
        
        d20pfsrd.com doesn't list individual spells on /magic/all-spells/, but they ARE
        linked from class spell list pages like the Sorcerer/Wizard list.
        
        Returns:
            List of spell detail pages
        """
        print("[SRD Crawler] Starting direct spell detail crawl...")
        spell_pages = []
        
        # Crawl spell list pages where spells are actually linked
        spell_list_urls = [
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-sorcerer-and-wizard/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-cleric/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-druid/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-bard/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-ranger/",
            f"{self.BASE_URL}/magic/spell-lists-and-domains/spell-lists-paladin/",
        ]
        
        spell_links = set()
        
        for list_url in spell_list_urls:
            try:
                await asyncio.sleep(self.delay)
                async with session.get(list_url, timeout=30) as response:
                    if response.status != 200:
                        print(f"[SRD Crawler] Failed to fetch {list_url}: HTTP {response.status}")
                        continue
                    
                    html = await response.text()
                    soup = BeautifulSoup(html, 'html.parser')
                    
                    # Extract all spell links from the list
                    content = soup.find('div', class_='article-content') or soup.find('article')
                    if not content:
                        continue
                    
                    # Find all links that look like spell detail pages
                    # Pattern: /magic/all-spells/{letter}/{spell-name}/
                    for link in content.find_all('a', href=True):
                        href = urljoin(self.BASE_URL, link['href'])
                        # Match spell detail pages
                        if '/magic/all-spells/' in href and href.count('/') >= 6:
                            spell_links.add(href)
                    
            except Exception as e:
                print(f"[SRD Crawler] Error fetching spell list {list_url}: {e}")
                continue
        
        print(f"[SRD Crawler] Found {len(spell_links)} unique spell detail links from {len(spell_list_urls)} class lists")
        
        # Crawl each spell detail page
        for idx, spell_url in enumerate(spell_links):
            if len(spell_pages) >= self.max_pages:
                print(f"[SRD Crawler] Reached max pages limit ({self.max_pages})")
                break
            
            if spell_url in self.visited_urls:
                continue
            
            self.visited_urls.add(spell_url)
            
            try:
                await asyncio.sleep(self.delay)
                async with session.get(spell_url, timeout=30) as spell_response:
                    if spell_response.status != 200:
                        continue
                    
                    spell_html = await spell_response.text()
                    spell_soup = BeautifulSoup(spell_html, 'html.parser')
                    
                    # Extract title
                    title = spell_soup.find('h1')
                    title_text = title.get_text().strip() if title else spell_url.split('/')[-2]
                    
                    # Extract content
                    spell_content = spell_soup.find('div', class_='article-content')
                    if not spell_content:
                        spell_content = spell_soup.find('article')
                    
                    if spell_content:
                        content_text = self._extract_text(spell_content)
                        
                        page = SRDPage(
                            url=spell_url,
                            title=title_text,
                            category="spells",
                            content=content_text,
                            links=[],
                            raw_html=str(spell_content)
                        )
                        
                        spell_pages.append(page)
                        print(f"[SRD Crawler] [{len(spell_pages)}/{self.max_pages}] spells: {title_text}")
            
            except Exception as e:
                print(f"[SRD Crawler] Error fetching spell {spell_url}: {e}")
                continue
        
        return spell_pages


class SRDChunker:
    """
    Intelligently chunks SRD content for vector storage.
    Preserves semantic meaning while keeping chunks reasonably sized.
    """
    
    def __init__(self, chunk_size: int = 500, overlap: int = 50):
        """
        Args:
            chunk_size: Target chunk size in words
            overlap: Word overlap between chunks
        """
        self.chunk_size = chunk_size
        self.overlap = overlap
    
    def chunk_page(self, page: SRDPage, page_number: int = 0) -> list[SRDChunk]:
        """
        Chunk a single SRD page into semantic chunks.
        
        Args:
            page: SRDPage to chunk
            page_number: Logical page number for chunking
        
        Returns:
            List of SRDChunk objects
        """
        chunks = []
        
        # For spells, create a dedicated title chunk first to improve semantic matching
        if page.category == "spells":
            # Get first 100 words of content for context
            content_words = page.content.split()[:100]
            first_content = ' '.join(content_words)
            
            # Create title-focused chunk: repeat the title for strong semantic matching
            title_chunk_text = f"{page.title}. {page.title} is a Pathfinder spell. {page.title}. {first_content}"
            
            title_chunk = SRDChunk(
                id=self._generate_chunk_id(page.url, "title", 0),
                text=title_chunk_text,
                source=f"d20pfsrd.com - {page.title}",
                url=page.url,
                category=page.category,
                subcategory="title",
                page=page_number,
                metadata={"type": "spell", "is_title_chunk": True}
            )
            chunks.append(title_chunk)
        
        # Split by major sections (headings)
        sections = self._split_by_headers(page.content)
        
        for section_title, section_text in sections:
            # Further split long sections
            section_chunks = self._split_text_chunks(section_text)
            
            for i, chunk_text in enumerate(section_chunks):
                # Generate stable ID
                chunk_id = self._generate_chunk_id(page.url, section_title, i)
                
                # Extract metadata
                metadata = self._extract_metadata(chunk_text, page)
                
                chunk = SRDChunk(
                    id=chunk_id,
                    text=chunk_text,
                    source=f"d20pfsrd.com - {page.title}",
                    url=page.url,
                    category=page.category,
                    subcategory=section_title,
                    page=page_number,
                    metadata=metadata
                )
                chunks.append(chunk)
        
        return chunks
    
    def _split_by_headers(self, text: str) -> list[tuple[str, str]]:
        """Split text by section headers"""
        sections = []
        current_header = "Introduction"
        current_text = []
        
        for line in text.split('\n'):
            # Check if line looks like a header (all caps, short, etc.)
            if self._is_header(line):
                # Save previous section
                if current_text:
                    sections.append((current_header, '\n'.join(current_text)))
                
                # Start new section
                current_header = line.strip()
                current_text = []
            else:
                current_text.append(line)
        
        # Save last section
        if current_text:
            sections.append((current_header, '\n'.join(current_text)))
        
        return sections
    
    def _is_header(self, line: str) -> bool:
        """Heuristic to detect if a line is a section header"""
        line = line.strip()
        
        # Empty lines aren't headers
        if not line:
            return False
        
        # Short lines in all caps or title case
        if len(line) < 100 and (line.isupper() or line.istitle()):
            # But not if it's a full sentence
            if not line.endswith('.'):
                return True
        
        return False
    
    def _split_text_chunks(self, text: str) -> list[str]:
        """Split text into chunks with overlap"""
        words = text.split()
        chunks = []
        
        start = 0
        while start < len(words):
            end = min(start + self.chunk_size, len(words))
            chunk_words = words[start:end]
            chunks.append(' '.join(chunk_words))
            
            # Move forward with overlap
            start += self.chunk_size - self.overlap
        
        return chunks if chunks else [text]
    
    def _generate_chunk_id(self, url: str, section: str, index: int) -> str:
        """Generate stable chunk ID"""
        content = f"{url}_{section}_{index}"
        return hashlib.md5(content.encode()).hexdigest()
    
    def _extract_metadata(self, text: str, page: SRDPage) -> dict[str, Any]:
        """Extract metadata from chunk text"""
        metadata = {}
        
        # Detect specific content types
        if re.search(r'\b(spell|casting time|range|duration)\b', text, re.I):
            metadata['type'] = 'spell'
        elif re.search(r'\b(feat|prerequisite|benefit)\b', text, re.I):
            metadata['type'] = 'feat'
        elif re.search(r'\b(class|level|base attack|saving throw)\b', text, re.I):
            metadata['type'] = 'class'
        elif re.search(r'\b(CR|XP|AC|HD)\b', text):
            metadata['type'] = 'monster'
        else:
            metadata['type'] = 'general'
        
        # Extract level/CR if present
        level_match = re.search(r'\b(?:level|CR)\s+(\d+)', text, re.I)
        if level_match:
            metadata['level'] = int(level_match.group(1))
        
        return metadata


async def ingest_srd_to_database(
    crawler: SRDCrawler,
    chunker: SRDChunker,
    qdrant_client,
    postgres_client,
    category: Optional[str] = None
) -> int:
    """
    Full SRD ingestion pipeline: crawl → chunk → embed → store.
    Uses streaming approach to minimize memory usage.
    
    Args:
        crawler: SRDCrawler instance
        chunker: SRDChunker instance
        qdrant_client: QdrantClient instance
        postgres_client: PostgresClient instance
        category: Specific category to ingest, or None for all
    
    Returns:
        Number of chunks ingested
    """
    print("[SRD Ingestion] Starting streaming ingestion...")
    
    # Batch accumulator
    batch_size = 100
    batch_chunks = []
    total_ingested = 0
    
    # Start crawling with callback for each page
    if category:
        categories = {category: crawler.CATEGORIES.get(category, "/")}
    else:
        categories = crawler.CATEGORIES
    
    async with aiohttp.ClientSession() as session:
        for cat_name, cat_path in categories.items():
            print(f"[SRD Ingestion] Starting category: {cat_name}")
            start_url = urljoin(crawler.BASE_URL, cat_path)
            
            # Crawl with inline processing
            async for page in _crawl_and_yield(crawler, session, start_url, cat_name):
                # Chunk immediately
                page_chunks = chunker.chunk_page(page)
                
                for chunk in page_chunks:
                    # Add to batch
                    batch_chunks.append({
                        "id": chunk.id,
                        "text": chunk.text,
                        "source": chunk.source,
                        "category": chunk.category,
                        "url": chunk.url,
                        "metadata": {
                            "subcategory": chunk.subcategory,
                            "page": chunk.page,
                            **chunk.metadata
                        }
                    })
                    
                    # Write batch when full
                    if len(batch_chunks) >= batch_size:
                        try:
                            embeddings = [encode_text(c["text"]) for c in batch_chunks]
                            qdrant_client.upsert_chunks(batch_chunks, embeddings)
                            
                            # Save metadata to PostgreSQL
                            for chunk_dict in batch_chunks:
                                await postgres_client.save_lore_metadata(
                                    chunk_dict["source"],
                                    chunk_dict["metadata"].get("page", 0),
                                    chunk_dict["category"],
                                    chunk_dict["id"]
                                )
                            
                            total_ingested += len(batch_chunks)
                            print(f"[SRD Ingestion] Progress: {total_ingested} chunks ingested")
                            batch_chunks = []  # Clear batch
                            
                        except Exception as e:
                            print(f"[SRD Ingestion] Error ingesting batch: {e}")
                            batch_chunks = []  # Clear bad batch
                
                if len(crawler.pages) >= crawler.max_pages:
                    print(f"[SRD Ingestion] Reached max pages limit ({crawler.max_pages})")
                    break
            
            if len(crawler.pages) >= crawler.max_pages:
                break
    
    # Write final partial batch
    if batch_chunks:
        try:
            embeddings = [encode_text(c["text"]) for c in batch_chunks]
            qdrant_client.upsert_chunks(batch_chunks, embeddings)
            
            for chunk_dict in batch_chunks:
                await postgres_client.save_lore_metadata(
                    chunk_dict["source"],
                    chunk_dict["metadata"].get("page", 0),
                    chunk_dict["category"],
                    chunk_dict["id"]
                )
            
            total_ingested += len(batch_chunks)
            print(f"[SRD Ingestion] Progress: {total_ingested} chunks ingested")
        except Exception as e:
            print(f"[SRD Ingestion] Error ingesting final batch: {e}")
    
    print(f"[SRD Ingestion] Complete! Ingested {total_ingested} chunks")
    return total_ingested


async def _crawl_and_yield(crawler, session, url, category, depth=0, max_depth=3):
    """
    Generator that yields pages as they're crawled (streaming).
    Avoids loading all pages into memory.
    """
    # Safety checks
    if depth > max_depth:
        return
    if len(crawler.pages) >= crawler.max_pages:
        return
    if url in crawler.visited_urls:
        return
    if not url.startswith(crawler.BASE_URL):
        return
    
    crawler.visited_urls.add(url)
    
    # Fetch page
    try:
        await asyncio.sleep(crawler.delay)
        async with session.get(url, timeout=30) as response:
            if response.status != 200:
                return
            html = await response.text()
    except Exception as e:
        print(f"[SRD Crawler] Error fetching {url}: {e}")
        return
    
    # Parse page
    try:
        soup = BeautifulSoup(html, 'html.parser')
        title = soup.title.string if soup.title else url.split('/')[-1]
        text = crawler._extract_text(soup.body if soup.body else soup)
        
        # Extract links
        links = []
        for link in soup.find_all('a', href=True):
            full_url = urljoin(url, link['href'])
            if crawler._is_valid_srd_link(full_url, category):
                links.append(full_url)
        
        # Create page object
        page = SRDPage(
            url=url,
            title=title,
            category=category,
            content=text,
            links=links,
            raw_html=html
        )
        
        crawler.pages.append(page)
        page_num = len(crawler.pages)
        print(f"[SRD Crawler] [{page_num}/{crawler.max_pages}] {category}: {title}")
        
        # Yield immediately for processing
        yield page
        
        # Find and recurse into links (if not at max depth/pages)
        if depth < max_depth and len(crawler.pages) < crawler.max_pages:
            links = []
            for link in soup.find_all('a', href=True):
                full_url = urljoin(url, link['href'])
                if crawler._is_valid_srd_link(full_url, category) and full_url not in crawler.visited_urls:
                    links.append(full_url)
            
            # Recurse with limit
            # For spell lists, follow more links to get individual spells
            link_limit = 200 if 'spell' in url.lower() else 20
            for link in links[:link_limit]:
                if len(crawler.pages) >= crawler.max_pages:
                    break
                async for sub_page in _crawl_and_yield(crawler, session, link, category, depth + 1, max_depth):
                    yield sub_page
                    
    except Exception as e:
        print(f"[SRD Crawler] Error parsing {url}: {e}")


if __name__ == "__main__":
    # Test streaming ingestion
    async def test():
        from services.shared.qdrant_client import QdrantClient
        from services.shared.postgres_client import PostgresClient
        
        crawler = SRDCrawler(max_pages=10, delay=0.5)
        chunker = SRDChunker(chunk_size=500, overlap=50)
        qdrant = QdrantClient()
        postgres = PostgresClient()
        
        # Test streaming ingestion
        count = await ingest_srd_to_database(crawler, chunker, qdrant, postgres, "spells")
        print(f"\nIngested {count} chunks total")
    
    asyncio.run(test())
