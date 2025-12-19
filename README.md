# Pathfinder 1E Autonomous GM

A Python-based multi-agent Game Master system for Pathfinder 1E that integrates with Foundry VTT.

## Architecture

7-agent system using **hub-and-spoke** topology (Orchestrator as central hub):

```
                    ┌─────────────────┐
                    │  Orchestrator   │ ← Central Authority
                    │     (Hub)       │
                    └────────┬────────┘
                             │
        ┌────────────────────┼────────────────────┐
        │         │          │          │         │
   ┌────▼───┐ ┌──▼──┐ ┌────▼────┐ ┌──▼──┐ ┌────▼────┐
   │Narrative│ │Rules│ │Intent   │ │Lore │ │Foundry  │
   │   GM    │ │     │ │& State  │ │     │ │ Bridge  │
   └─────────┘ └─────┘ └─────────┘ └─────┘ └─────────┘
                                                │
                                           ┌────▼────┐
                                           │ Critic  │
                                           └─────────┘
```

### Agent Responsibilities

| Agent | Role | Can Do | Cannot Do |
|-------|------|--------|-----------|
| **Orchestrator** | Central authority & router | Track game phase, route messages, apply pacing | Narrate, roll dice, talk to Foundry |
| **Narrative GM** | Player-facing storytelling | Scene descriptions, NPC dialogue, immersive text | Reference mechanics, decide outcomes |
| **Rules Arbiter** | Pathfinder 1E mechanics | Calculate DCs, adjudicate actions, run combat | Generate narrative, modify lore |
| **Player Intent** | Input parser & PC state | Parse player commands, track HP/spells/abilities | Narrate, decide success/failure |
| **Lore Agent** | Canon knowledge | Provide module/SRD content, flag canon violations | Narrate, adjudicate rules |
| **Foundry Bridge** | Foundry VTT integration | Sync tokens, chat, initiative with Foundry | Make game logic decisions |
| **Critic** | Quality oversight | Review outputs, suggest improvements | Block gameplay, talk to players |

## Technology Stack

- **Python 3.12**
- **[Strands Agents](https://github.com/crewai-ai/strands)**: Multi-agent framework
- **A2A (Agent-to-Agent)**: JSON-RPC message protocol via `strands-agents[a2a]`
- **Docker Compose**: Development orchestration (10 containers: 7 agents + 3 databases)
- **Pydantic**: Schema validation for all I/O

### Data Persistence Layer

**3-Tier Architecture** for optimal performance and durability:

| Tier | Technology | Purpose | TTL/Durability |
|------|-----------|---------|----------------|
| **Hot Cache** | Redis 7 | Session state, combat rounds | 1h-24h TTL |
| **Persistent Storage** | PostgreSQL 16 | Character sheets, audit logs | Permanent |
| **Vector Search** | Qdrant | Lore/module semantic search | Permanent |

- **Redis**: Fast in-memory cache for game phase, combat state, character snapshots
- **PostgreSQL**: ACID-compliant storage for character progression, session history, audit trail
- **Qdrant**: 384-dim COSINE similarity search for module content and SRD lookups

## Project Structure

```
PathfinderGmAgent/
├── services/
│   ├── shared/             # Shared utilities (peer to agents)
│   │   ├── __init__.py
│   │   ├── a2a_envelope.py # Message envelope schema
│   │   ├── a2a_client.py   # HTTP-based A2A client
│   │   ├── models.py       # Pydantic I/O models
│   │   ├── config.py       # Configuration management
│   │   ├── model_loader.py # LLM model factory
│   │   ├── redis_client.py # Redis cache wrapper
│   │   ├── postgres_client.py # PostgreSQL async client
│   │   └── qdrant_client.py   # Vector search client
│   ├── ingestion/          # Data pipeline (no LLM)
│   │   ├── README.md       # Pipeline architecture docs
│   │   ├── snapshot_store.py # HTML cache with URL structure
│   │   ├── crawler.py      # Fetch HTML from d20pfsrd.com
│   │   ├── parser.py       # HTML → structured data
│   │   ├── schema.py       # Canonical JSON schemas
│   │   ├── chunker.py      # Text chunking
│   │   ├── embedder.py     # Vector generation
│   │   ├── indexer.py      # Qdrant storage
│   │   └── pipeline.py     # ETL orchestration
│   ├── orchestrator/
│   │   ├── main.py         # Agent entrypoint
│   │   ├── Dockerfile
│   │   ├── requirements.txt
│   │   └── __init__.py
│   ├── narrative/
│   ├── rules/
│   ├── intent/
│   ├── lore/               # Query agent only (uses LLM)
│   ├── foundry_bridge/
│   └── critic/
│
├── snapshots/              # HTML cache (gitignored)
├── docker-compose.yml      # Dev environment (10 containers)
├── .env.example            # Example configuration
├── README.md
└── LICENSE
```

## Getting Started

### Prerequisites

- Docker & Docker Compose
- OpenAI API key (or other Strands-compatible LLM backend)

### Environment Setup

1. Create `.env` file (copy from `.env.example`):

```bash
# Required
OPENAI_API_KEY=your_key_here
STRANDS_BACKEND=openai      # openai, anthropic, or ollama
LLM_MODEL=gpt-4             # Model ID for your chosen backend

# Optional
FOUNDRY_API_URL=http://localhost:30000/api
```

**Supported Backends:**
- `openai`: GPT-4, GPT-3.5-turbo, etc.
- `anthropic`: Claude 3 Opus, Sonnet, etc.
- `ollama`: Local models (Llama 3, Mistral, Qwen 2.5, etc.)

2. Build and start all services (agents + databases):

```bash
docker compose up --build
```

3. Services will be available on:

**Agents:**
- Orchestrator: `http://localhost:9000`
- Narrative: `http://localhost:9001`
- Rules: `http://localhost:9002`
- Intent: `http://localhost:9003`
- Lore: `http://localhost:9004`
- Foundry Bridge: `http://localhost:9005`
- Critic: `http://localhost:9006`

**Databases:**
- Redis: `localhost:6379`
- PostgreSQL: `localhost:5432` (DB: `pathfinder_gm`)
- Qdrant: `http://localhost:6333` (REST), `localhost:6334` (gRPC)

### Running Individual Services

Each agent has its own Dockerfile and can be built/run independently:

```bash
docker build -f services/narrative/Dockerfile -t pathfinder-narrative .
docker run -p 9001:9000 \
  -e OPENAI_API_KEY=your_key \
  -e A2A_HOST=0.0.0.0 \
  -e A2A_PORT=9000 \
  pathfinder-narrative
```

## A2A Message Protocol

All inter-agent communication uses JSON envelopes (serialized as text in A2A `message/send` requests):

```json
{
  "sender": "orchestrator",
  "recipient": "narrative",
  "type": "query",
  "correlation_id": "uuid-here",
  "payload": {
    "action": "I attack the goblin",
    "outcome": "success",
    "mechanical_details": {"damage": "1d8+3"}
  }
}
```

Message types:
- `event`: Fire-and-forget notification
- `query`: Request for information/action
- `response`: Reply to a query
- `critique`: Feedback from Critic

## Key Design Decisions

### 1. Hub-and-Spoke (No Peer-to-Peer)

All messages route through the Orchestrator, ensuring:
- Central authority for game flow
- Consistent state management
- Clear responsibility boundaries

### 2. Strict Agent Separation

- **Narrative** never does mechanics
- **Rules** never narrates
- **Only Foundry Bridge** talks to Foundry

### 3. Schema Validation Everywhere

Every agent uses Pydantic models for type safety and runtime validation. For agents with LLM-generated output (like Narrative), structured output is configured at the Agent level.

### 4. Three-Tier Data Persistence

- **Hot (Redis)**: Session state, combat rounds with TTL for automatic cleanup
- **Warm (PostgreSQL)**: Character sheets, session history with full audit trail
- **Search (Qdrant)**: Vector embeddings for semantic lore/module search

### 5. Critic is Advisory Only

The Critic **never blocks** gameplay—only suggests improvements. Orchestrator decides whether to accept.

### 6. Each Agent is Its Own App

Co-located code: `services/<agent>/main.py` + `Dockerfile` + `requirements.txt` for independent deployment.

## Development

### Testing Without Foundry

Before Foundry VTT integration is complete, you can test the GM system using the included test clients:

**Option 1: Interactive Python Client (Recommended)**

```bash
# Make sure agents are running
docker compose up

# In another terminal, run the interactive client
python test_client.py --interactive

# Or send a single action
python test_client.py "I attack the goblin with my sword"
```

The interactive client provides a conversational interface:
```
Pathfinder 1E Autonomous GM - Test Client
======================================================================

Enter your character name: Valeros

Welcome, Valeros!

Valeros> I look around the tavern
→ Sending to Orchestrator: I look around the tavern

──────────────────────────────────────────────────────────────────────
GM: The Rusty Dragon tavern bustles with evening activity...
──────────────────────────────────────────────────────────────────────
```

**Option 2: Shell Script (Quick Testing)**

```bash
./test_orchestrator.sh "I search for traps"
./test_orchestrator.sh "I cast magic missile" "Ezren"
```

Requires: `jq` for JSON parsing (`sudo apt install jq` on Ubuntu)

**Option 3: Raw HTTP with curl**

```bash
curl -X POST http://localhost:9000/ \
  -H "Content-Type: application/json" \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "message/send",
    "params": {
      "message": {
        "role": "user",
        "content": [{
          "type": "text",
          "text": "{\"sender\":\"test\",\"recipient\":\"orchestrator\",\"type\":\"query\",\"correlation_id\":\"123\",\"payload\":{\"player_name\":\"Test\",\"raw_input\":\"I look around\"}}"
        }]
      }
    }
  }'
```

### Local Development (No Docker)

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate

pip install strands-agents strands-agents[a2a] pydantic

# Run an agent
python -m services.narrative.main
```

### Testing Agent Communication

```python
from services.shared.a2a_client import A2AClient
from services.shared.a2a_envelope import A2AEnvelope

client = A2AClient("http://localhost:9001/")
envelope = A2AEnvelope(
    sender="test",
    recipient="narrative",
    type="query",
    correlation_id="test-123",
    payload={"action": "describe the tavern"}
)
response = client.send_message(envelope)
print(response)
```

## Data Ingestion Pipeline

The project includes a separate ingestion pipeline for processing d20pfsrd.com content:

```
Crawler → HTML Snapshots → Parser → Canonical JSON → Chunker → Qdrant
```

See [services/ingestion/README.md](services/ingestion/README.md) for detailed architecture.

**Quick Start - Crawl Spells:**
```bash
# Crawl spell pages to local snapshot cache
python services/ingestion/cli.py crawl spells --max-pages 3000

# Check status
python services/ingestion/cli.py status
```

**Key Features:**
- HTML snapshots mirror website structure (no re-crawling during development)
- Respectful crawling: 1-2 req/sec rate limit
- Smart URL filtering: only content pages, no forums/search/generators
- Automatic deduplication via snapshot cache
- Rule-aware parser with canonical schemas (coming soon)
- Title chunk strategy for semantic search
- Hybrid search with title boosting

## Roadmap

- [x] HTML snapshot storage for d20pfsrd.com
- [x] Semantic vector search with Qdrant
- [x] Hybrid search (semantic + title boosting)
- [ ] Complete ingestion pipeline (parser → chunker → indexer)
- [ ] PDF OCR ingestion for modules
- [ ] Persistent character state storage
- [ ] Human GM intervention UI
- [ ] Session replay/logging
- [ ] Combat visualizer
- [ ] Voice input/output

## License

See [LICENSE](LICENSE)

Pathfinder 1E is a trademark of Paizo Inc.

