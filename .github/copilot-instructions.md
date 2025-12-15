# Copilot / AI Agent Instructions — PathfinderGmAgent

## Purpose
Python multi-agent "Autonomous GM" for Pathfinder 1e, intended to integrate with Foundry VTT. See [README.md](../README.md).

## Big Picture
- **7-agent hub-and-spoke architecture** with Orchestrator as central hub
- Each agent runs as an independent Docker container via [docker-compose.yml](../docker-compose.yml)
- Inter-agent messages are JSON envelopes (schema: `A2AEnvelope`) sent as plain text inside A2A `message/send` JSON-RPC requests
- Built with **strands-agents** and **strands-agents[a2a]** only (no external A2A SDK)

## Key Code Locations

### Shared Package
- [services/shared/a2a_envelope.py](../services/shared/a2a_envelope.py) — Message envelope schema
- [services/shared/a2a_client.py](../services/shared/a2a_client.py) — Stdlib HTTP A2A client (no external SDK imports)
- [services/shared/models.py](../services/shared/models.py) — Pydantic I/O schemas for all agents
- [services/shared/config.py](../services/shared/config.py) — Configuration management from environment variables
- [services/shared/model_loader.py](../services/shared/model_loader.py) — LLM model factory (config-driven)

### Agent Entrypoints
Each agent is its own app, co-located with its Dockerfile:
- Orchestrator: [services/orchestrator/main.py](../services/orchestrator/main.py)
- Narrative GM: [services/narrative/main.py](../services/narrative/main.py)
- Rules Arbiter: [services/rules/main.py](../services/rules/main.py)
- Player Intent: [services/intent/main.py](../services/intent/main.py)
- Lore Agent: [services/lore/main.py](../services/lore/main.py)
- Foundry Bridge: [services/foundry_bridge/main.py](../services/foundry_bridge/main.py)
- Critic: [services/critic/main.py](../services/critic/main.py)

## Architecture Rules (Enforce in Code)

1. **Hub-and-Spoke**: Orchestrator is the hub; no peer-to-peer shortcuts between other agents.
2. **Foundry Isolation**: Only Foundry Bridge talks to Foundry VTT.
3. **Strict Separation**:
   - Narrative agent: NEVER output mechanics
   - Rules agent: NEVER narrate
   - Intent agent: Parse input only, never decide outcomes
   - Lore agent: Provide info only, never narrate or adjudicate
   - Critic: Advisory only, never blocks

## Strands/A2A Conventions

- A2A servers started via `strands.multiagent.a2a.A2AServer(...).serve(app_type="starlette")`
- Orchestrator calls agents using JSON-RPC `message/send` to `/` (stdlib HTTP client in [services/shared/a2a_client.py](../services/shared/a2a_client.py))
- Agent outputs are schema-validated using `structured_output_model` (Pydantic models in [services/shared/models.py](../services/shared/models.py))

## Developer Workflow

- **Build/run all**: `docker compose up --build`
- **Individual agent**:
  ```bash
  docker build -f services/narrative/Dockerfile -t narrative .
  docker run -p 9001:9000 -e OPENAI_API_KEY=key narrative
  ```
- Each agent has its own Dockerfile under `services/<agent>/Dockerfile`
- Agents listen on port 9000 inside containers, mapped to host ports 9000-9006

## Message Flow Example

**Player action → Orchestrator pipeline:**

1. Orchestrator receives player input
2. Sends to Intent agent → parses into structured intent
3. Sends to Rules agent → adjudicates mechanics
4. Sends to Narrative agent → generates player-facing text
5. (Optional) Sends to Critic → reviews quality
6. Returns final output (narrative + mechanics)

**A2A Envelope Format:**
```json
{
  "sender": "orchestrator",
  "recipient": "narrative",
  "type": "query",
  "correlation_id": "uuid",
  "payload": { ... }
}
```

## Pathfinder 1E Specific

- Rules agent implements: d20 rolls, DCs, combat (initiative/attacks/damage), skills, saves, spells, conditions
- Lore agent provides: SRD lookups, module content, canon checking
- Narrative agent maintains: Golarion tone, heroic fantasy, immersive descriptions

## Common Patterns

### Adding a New Agent
1. Create `services/new_agent/main.py` with `Agent(...)` and `A2AServer(...).serve()`
2. Add Dockerfile, requirements.txt, __init__.py
3. Add service to `docker-compose.yml`
4. Register URL in Orchestrator's environment variables

### Agent Template
```python
from strands import Agent
from strands.multiagent.a2a import A2AServer
from services.shared.model_loader import get_model
from services.shared.models import YourOutputModel

def build_agent() -> Agent:
    return Agent(
        name="YourAgent",
        model=get_model(),
        system_prompt="...",
        structured_output_model=YourOutputModel,
    )

def main():
    A2AServer(build_agent()).serve(app_type="starlette")

if __name__ == "__main__":
    main()
```

### A2A Client Usage
```python
from services.shared.a2a_client import A2AClient
from services.shared.a2a_envelope import A2AEnvelope

client = A2AClient("http://narrative:9000/")
envelope = A2AEnvelope(
    sender="orchestrator",
    recipient="narrative",
    type="query",
    correlation_id="uuid",
    payload={"action": "..."}
)
response = client.send_message(envelope)
```

### Model Configuration
The system uses a config-driven approach to LLM model selection:

```python
from services.shared.model_loader import get_model

# In agent __init__:
self.agent = Agent(
    name="YourAgent",
    model=get_model(),  # Loads model based on STRANDS_BACKEND and LLM_MODEL env vars
    system_prompt="...",
)
```

**Environment variables:**
- `STRANDS_BACKEND`: `openai`, `anthropic`, or `ollama`
- `LLM_MODEL`: Model ID (e.g., `gpt-4`, `claude-3-sonnet-20240229`, `llama3:latest`)
- `OPENAI_API_KEY`: For OpenAI backend
- `ANTHROPIC_API_KEY`: For Anthropic backend
- `OLLAMA_HOST`: For Ollama backend (default: `http://0.0.0.0:11434`)

The `model_loader.py` factory handles backend-specific initialization, making it easy to switch between providers without code changes.

## Development Guidelines

- **Each agent is autonomous**: Can be built, tested, deployed independently
- **No shared state**: Agents communicate only via A2A messages
- **Schema-first**: Define Pydantic models before implementing agent logic
- **Type safety**: Use type hints everywhere
- **Idempotency**: Agents should handle duplicate messages gracefully
- **Error handling**: Agents should return structured errors, not crash
- **Config-driven**: Use environment variables for all configuration (models, URLs, keys)

## Testing Strategy

1. **Unit**: Test agent logic in isolation (mock LLM responses)
2. **Integration**: Test A2A message round-trips between pairs of agents
3. **End-to-end**: Test full Orchestrator pipeline with real LLM calls
4. **Load**: Test concurrent requests to agents

## Reference Projects

- V20 Game Master (`../v20GameMaster/`): Similar multi-agent structure for Vampire: The Masquerade V20
