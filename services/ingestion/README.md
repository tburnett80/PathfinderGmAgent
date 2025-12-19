# Pathfinder SRD Ingestion Pipeline

**Pure data processing pipeline for d20pfsrd.com content (no LLM required)**

## Architecture

```
┌──────────┐      ┌──────────────────┐      ┌────────────────┐
│ Crawler  │─────▶│ HTML Snapshot    │─────▶│ Rule-Aware     │
│          │      │ Store            │      │ Parser         │
└──────────┘      └──────────────────┘      └────────────────┘
                                                     │
                                                     ▼
┌──────────┐      ┌──────────────────┐      ┌────────────────┐
│ Qdrant   │◀─────│ Chunker +        │◀─────│ Canonical Rule │
│ (vectors)│      │ Embedder         │      │ JSON           │
└──────────┘      └──────────────────┘      └────────────────┘
```

## Components

### 1. Crawler (`crawler.py`)
- **Purpose**: Fetch HTML pages from d20pfsrd.com
- **Input**: Starting URLs, category filters
- **Output**: Raw HTML saved to snapshot store
- **Features**:
  - Respectful crawling (1s delay between requests, configurable)
  - User-Agent headers to avoid 410 Gone errors
  - Automatic deduplication (skips URLs already in snapshot store)
  - Smart URL filtering (see below)

**URL Filtering Rules:**

*Include Paths:*
- `/classes/` - Character classes (Fighter, Wizard, etc.)
- `/feats/` - Feats and abilities
- `/spells/` - Individual spell pages
- `/magic/` - Spell lists and magic items
- `/skills/` - Skills system
- `/conditions/` - Status conditions (poisoned, stunned, etc.)
- `/magic-items/` - Magic items and artifacts
- `/bestiary/` - Monsters and creatures

*Exclude Patterns:*
- Forums: `/forums/`
- Search: `/search/`
- Generators: `/random/`, `/generator/`
- External links: paizo.com, wikipedia.org, etc.
- Media files: `.jpg`, `.png`, `.pdf`, etc.
- Navigation: `/tag/`, `/author/`, `/feed/`
- Query strings and anchors: `?`, `#`

*Rate Limiting:*
- Default: 1 second between requests (1 req/sec)
- Configurable via `--delay` flag
- Concurrent requests: 3 max (to avoid overwhelming server)

### 2. HTML Snapshot Store (`snapshot_store.py`)
- **Purpose**: Cache raw HTML locally to avoid re-crawling
- **Storage**: Filesystem mirrors website structure
  - Example: `https://d20pfsrd.com/magic/all-spells/m/magic-missile/`
  - Saved as: `snapshots/magic/all-spells/m/magic-missile/index.html`
- **Features**:
  - Directory structure matches URL paths
  - Metadata stored alongside HTML (timestamp, URL, headers)
  - Fast existence checks before crawling
  - Preserves source of truth for debugging

### 3. Rule-Aware Parser (`parser.py`)
- **Purpose**: Parse HTML into structured, typed data
- **Input**: Raw HTML from snapshots
- **Output**: Canonical JSON (Pydantic schemas)
- **Features**:
  - Content-type detection (spell, class, feat, monster, etc.)
  - Breadcrumb removal
  - Section extraction
  - Metadata extraction

### 4. Schema Definitions (`schema.py`)
- **Purpose**: Canonical data models for Pathfinder content
- **Models**:
  - `SpellSchema`: name, school, level, casting_time, range, duration, description
  - `ClassSchema`: name, hit_die, skills, class_features
  - `FeatSchema`: name, prerequisites, benefit
  - `MonsterSchema`: name, CR, type, stats, abilities
- **Benefits**:
  - Type safety
  - Validation
  - Versioning
  - Easy serialization

### 5. Chunker (`chunker.py`)
- **Purpose**: Split content into searchable chunks
- **Input**: Canonical JSON
- **Output**: Text chunks with metadata
- **Strategy**:
  - Title chunk: Repeat spell name 3x for semantic matching
  - Content chunks: 500 words with 50-word overlap
  - Section-aware splitting

### 6. Embedder (`embedder.py`)
- **Purpose**: Generate semantic vectors
- **Model**: BAAI/bge-small-en-v1.5 (384 dimensions)
- **Input**: Text chunks
- **Output**: Embedding vectors

### 7. Indexer (`indexer.py`)
- **Purpose**: Store vectors and metadata in Qdrant
- **Input**: Chunks + embeddings + metadata
- **Output**: Indexed vectors in Qdrant

### 8. Pipeline Orchestrator (`pipeline.py`)
- **Purpose**: Coordinate the full ETL flow
- **Features**:
  - Step-by-step execution
  - Resume from any step
  - Error handling and retry logic
  - Progress tracking

## Directory Structure

```
services/ingestion/
├── README.md                 # This file
├── __init__.py
├── crawler.py                # Step 1: Fetch HTML
├── snapshot_store.py         # Step 2: Store raw HTML
├── parser.py                 # Step 3: Parse to structured data
├── schema.py                 # Canonical JSON schemas
├── chunker.py                # Step 4: Create searchable chunks
├── embedder.py               # Step 5: Generate vectors
├── indexer.py                # Step 6: Store in Qdrant
├── pipeline.py               # Orchestrates full flow
└── cli.py                    # Command-line interface

snapshots/                    # HTML cache (gitignored)
├── magic/
│   └── all-spells/
│       ├── m/
│       │   └── magic-missile/
│       │       ├── index.html
│       │       └── metadata.json
│       └── b/
│           └── bane/
│               ├── index.html
│               └── metadata.json
└── classes/
    └── core-classes/
        └── wizard/
            ├── index.html
            └── metadata.json
```

## Usage

### Crawl Content (saves to snapshots/)

**Crawl spells** (uses specialized class list crawler):
```bash
python services/ingestion/cli.py crawl spells --max-pages 3000 --delay 1.0
```

**Crawl other categories**:
```bash
python services/ingestion/cli.py crawl classes --max-pages 500
python services/ingestion/cli.py crawl feats --max-pages 2000
python services/ingestion/cli.py crawl bestiary --max-pages 1500
```

### Check Snapshot Status
```bash
python services/ingestion/cli.py status
# Output:
#   Total snapshots:  2,952
#   Total size:       145.3 MB
#   Categories:
#     magic         2,952 pages
#     classes          12 pages
#     feats         1,243 pages
```

### Clear Cached Snapshots
```bash
python services/ingestion/cli.py clear spells
# Deletes all snapshots in spells category
```

### Full Pipeline (Coming Soon)
```bash
# Future: Full ETL pipeline
python services/ingestion/cli.py pipeline --category spells
# Will: crawl → parse → chunk → embed → index
```

## Benefits of This Architecture

### 1. **No Re-Crawling During Development**
- HTML snapshots persist across iterations
- Modify parser logic without hitting d20pfsrd.com
- Fast iteration cycle

### 2. **Reproducible Builds**
- Snapshots = source of truth
- Can reprocess same data with different logic
- Audit trail for what was ingested

### 3. **Testability**
- Each component has clear inputs/outputs
- Can test parser with fixture HTML
- No network dependencies in tests

### 4. **Resumability**
- Pipeline can restart from any step
- Failed crawls don't lose progress
- Parallel processing friendly

### 5. **Debugging**
- Raw HTML available for inspection
- Can trace issues to source
- Easy to add new parsers for edge cases

### 6. **Performance**
- Crawl once, parse many times
- No rate limiting concerns during development
- Can batch process snapshots

## Configuration

Environment variables:
- `SNAPSHOT_DIR`: Where to store HTML (default: `./snapshots`)
- `QDRANT_URL`: Qdrant endpoint (default: `http://localhost:6333`)
- `POSTGRES_URL`: PostgreSQL connection string
- `CRAWL_DELAY`: Seconds between requests (default: `1.0`)
- `USER_AGENT`: HTTP User-Agent header

## Design Decisions

### Why Filesystem for Snapshots?
- **Simple**: No database schema needed
- **Debuggable**: Can view HTML directly
- **Portable**: Easy to backup/transfer
- **Version Control**: Could track changes with git-lfs

### Why Mirror URL Structure?
- **Intuitive**: Easy to find specific pages
- **Organized**: Natural categorization
- **Collision-free**: URL paths are unique
- **Browsable**: Can explore with file manager

### Why Separate Parsing from Crawling?
- **Flexibility**: Change parsing without re-crawling
- **Speed**: Parse is faster than network I/O
- **Safety**: No risk of overloading d20pfsrd.com
- **Quality**: Can iterate on parser logic quickly

## Future Enhancements

- [ ] Incremental updates (detect changed pages)
- [ ] Parallel parsing (multiprocessing)
- [ ] Compression (gzip snapshots to save space)
- [ ] CDN integration (serve snapshots from S3)
- [ ] Change detection (diff snapshots over time)
- [ ] Validator (check parsed data quality)
