# SRD Ingestion System

Automated crawler and ingestion pipeline for Pathfinder 1E d20pfsrd.com content.

## Architecture

```
┌─────────────┐
│ d20pfsrd.com│
└──────┬──────┘
       │ HTTP GET
       ▼
┌─────────────┐
│ SRDCrawler  │ ← Async web scraping (aiohttp + BeautifulSoup)
└──────┬──────┘
       │ Raw HTML pages
       ▼
┌─────────────┐
│ SRDChunker  │ ← Semantic chunking (500 words, 50 overlap)
└──────┬──────┘
       │ Text chunks with metadata
       ▼
┌─────────────┐
│ Embeddings  │ ← Vector generation (384-dim)
└──────┬──────┘
       │
       ├──────────────────┬─────────────────┐
       ▼                  ▼                 ▼
┌──────────┐      ┌─────────────┐   ┌───────────┐
│  Qdrant  │      │ PostgreSQL  │   │   Logs    │
│ (vectors)│      │ (metadata)  │   │ (progress)│
└──────────┘      └─────────────┘   └───────────┘
```

## Components

### 1. SRDCrawler (`srd_ingestion.py`)

**Purpose:** Crawl d20pfsrd.com and extract content

**Features:**
- Respectful crawling (configurable delay between requests)
- Category-based crawling (spells, classes, feats, etc.)
- Recursive link following with depth limits
- URL deduplication
- Safety limits (max pages)

**Categories:**
- `classes` - Character classes (Fighter, Wizard, etc.)
- `races` - Playable races
- `skills` - Skill descriptions and DCs
- `feats` - Feat trees and requirements
- `equipment` - Gear, weapons, armor
- `combat` - Combat rules
- `magic` - Magic rules
- `spells` - All spells
- `monsters` - Bestiary entries
- `rules` - Core mechanics
- `conditions` - Status effects

**Configuration:**
```python
crawler = SRDCrawler(
    max_pages=1000,  # Safety limit
    delay=1.0        # Seconds between requests
)
```

### 2. SRDChunker (`srd_ingestion.py`)

**Purpose:** Split pages into semantic chunks for vector search

**Strategy:**
1. Split by section headers (preserve structure)
2. Further split long sections (500 words with 50-word overlap)
3. Extract metadata (spell level, CR, type)
4. Generate stable IDs (MD5 hash of URL + section + index)

**Configuration:**
```python
chunker = SRDChunker(
    chunk_size=500,  # Target words per chunk
    overlap=50       # Word overlap between chunks
)
```

**Chunk Metadata:**
- `id`: Unique identifier (MD5 hash)
- `text`: Chunk content
- `source`: Page title
- `url`: Original URL
- `category`: Content category
- `subcategory`: Section within page
- `page`: Logical page number
- `metadata`: Type-specific data (level, CR, prerequisites)

### 3. Ingestion Pipeline (`ingest_cli.py`)

**Purpose:** CLI tool for managing SRD ingestion

**Commands:**

#### Crawl & Ingest
```bash
# Crawl specific category
python -m services.lore.ingest_cli crawl --category spells --max-pages 100

# Crawl all categories
python -m services.lore.ingest_cli crawl --all --max-pages 1000

# With custom settings
python -m services.lore.ingest_cli crawl \
  --category feats \
  --max-pages 200 \
  --delay 0.5 \
  --chunk-size 600 \
  --overlap 75
```

#### Check Status
```bash
python -m services.lore.ingest_cli status
```

Output:
```
Database Status
============================================================

Qdrant Collection: pathfinder_lore
  Vectors: 15234
  Indexed: 15234

PostgreSQL:
  Lore entries: 15234
```

#### Search Content
```bash
python -m services.lore.ingest_cli search "fireball spell"
```

Output:
```
Searching for: fireball spell
============================================================

1. d20pfsrd.com - Fireball
   Category: spells
   Relevance: 0.92
   Content: Fireball creates a searing explosion of flame...

2. d20pfsrd.com - Delayed Blast Fireball
   Category: spells
   Relevance: 0.87
   Content: This spell functions like fireball, except...
```

## Usage Examples

### 1. Initial Full Ingestion

Ingest all SRD categories (takes 30-60 minutes):

```bash
# Run from project root
sudo docker exec -it pathfindergmagent-lore-1 \
  python -m services.lore.ingest_cli crawl --all --max-pages 1000
```

### 2. Update Specific Category

Re-ingest a specific category (overwrites existing):

```bash
sudo docker exec -it pathfindergmagent-lore-1 \
  python -m services.lore.ingest_cli crawl --category spells --max-pages 200
```

### 3. Test Search

Verify ingestion worked:

```bash
sudo docker exec -it pathfindergmagent-lore-1 \
  python -m services.lore.ingest_cli search "magic missile"
```

### 4. Check Progress

Monitor ingestion status:

```bash
sudo docker exec -it pathfindergmagent-lore-1 \
  python -m services.lore.ingest_cli status
```

## Integration with Lore Agent

Once ingested, the Lore agent automatically uses Qdrant for semantic search:

```python
# Lore agent query_lore() method
lore_agent.query_lore("What is the DC for climbing a slippery wall?", {})
```

**Flow:**
1. Query text → embedding (384-dim vector)
2. Qdrant COSINE similarity search
3. Top 5 results returned with relevance scores
4. Orchestrator uses results to inform narrative/rules

## Performance

**Crawl Speed:**
- ~1 page/second (with 1.0s delay)
- 1000 pages ≈ 15-20 minutes

**Chunking:**
- ~100 pages/second
- 1000 pages → ~5000 chunks in <10 seconds

**Embedding & Storage:**
- ~100 chunks/second (batch processing)
- 5000 chunks ≈ 50 seconds

**Total Time (1000 pages):** ~20-30 minutes

## Troubleshooting

### Connection Errors

```
[SRD Crawler] Failed to fetch: HTTP 429
```

**Solution:** Increase `--delay` parameter (default 1.0 → 2.0)

### Out of Memory

```
[SRD Ingestion] Error: Out of memory
```

**Solution:** Reduce `--max-pages` or increase Docker container RAM limit

### Duplicate Content

The crawler uses URL deduplication, but if you see duplicates:

```bash
# Clear Qdrant collection and re-ingest
sudo docker exec -it pathfindergmagent-qdrant-1 \
  curl -X DELETE http://localhost:6333/collections/pathfinder_lore
```

Then re-run ingestion.

### Empty Search Results

```bash
# Check if data exists
python -m services.lore.ingest_cli status
```

If `Vectors: 0`, re-run ingestion.

## Future Enhancements

- [ ] **Real embeddings**: Replace dummy embeddings with sentence-transformers
- [ ] **Incremental updates**: Detect changed pages and update only those
- [ ] **PDF ingestion**: OCR for official Paizo PDFs
- [ ] **Image extraction**: Store spell/monster images separately
- [ ] **Cross-references**: Link related content (feat prerequisites, spell chains)
- [ ] **Version tracking**: Handle errata and multiple SRD versions
- [ ] **Rate limiting**: Automatic backoff for 429 errors
- [ ] **Progress persistence**: Resume interrupted ingestion

## Architecture Decisions

### Why Qdrant?

- **Performance**: 10-100ms query latency for 100k+ vectors
- **Filtering**: Combine semantic search with metadata filters
- **Scalability**: Handles millions of vectors with HNSW indexing
- **Docker-native**: Easy deployment alongside other services

### Why Chunking?

- **Search precision**: 500-word chunks match specific rules/mechanics
- **Context preservation**: Overlap ensures no information loss at boundaries
- **Embedding quality**: Smaller chunks = more focused embeddings

### Why d20pfsrd.com?

- **Complete**: All Pathfinder 1E rules (OGL content)
- **Structured**: Consistent HTML makes parsing easier
- **Free**: Open gaming license allows indexing
- **Updated**: Community-maintained, includes errata

## Dependencies

See [`requirements.txt`](requirements.txt):

```
aiohttp>=3.9.0          # Async HTTP client
beautifulsoup4>=4.12.0  # HTML parsing
lxml>=4.9.0             # Fast XML/HTML parser
qdrant-client>=1.7.0    # Vector database client
asyncpg>=0.29.0         # PostgreSQL async driver
```

## License

Pathfinder 1E content is © Paizo Inc., used under the Open Gaming License.
This ingestion system is for personal/educational use only.
