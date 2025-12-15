# Quick Start Guide - Testing Without Foundry

## Prerequisites

1. Docker and Docker Compose installed
2. Python 3.12+ (for test client)
3. `.env` file configured with your LLM backend
4. **If using Ollama**: Ollama must be running on your host machine

## Step 1: Configure Environment

Create a `.env` file:

```bash
# For OpenAI
STRANDS_BACKEND=openai
OPENAI_API_KEY=your_openai_api_key_here
LLM_MODEL=gpt-4

# OR for local Ollama (requires Ollama running on host)
STRANDS_BACKEND=ollama
LLM_MODEL=mistral:7b
OLLAMA_HOST=http://host.docker.internal:11434
```

**Important for Ollama users:**
- Install Ollama from https://ollama.ai
- Pull your model: `ollama pull mistral:7b`
- Ensure Ollama is running: `ollama serve`
- Use `host.docker.internal:11434` in Docker to access host's Ollama

## Step 2: Start the Agents

```bash
# Start all agents (this may take a few minutes on first run)
docker compose up --build

# Or run in detached mode
docker compose up -d

# Check logs
docker compose logs -f orchestrator
```

Wait until you see agents reporting ready:
```
orchestrator    | [OrchestratorGM] Agent ready
narrative       | [NarrativeGM] Agent ready
rules           | [RulesArbiter] Agent ready
...
```

## Step 3: Test the System

### Interactive Mode (Best for testing)

```bash
# In a new terminal
python test_client.py --interactive
```

Example session:
```
Enter your character name: Valeros

Valeros> I enter the tavern and look around
→ Sending to Orchestrator: I enter the tavern and look around

──────────────────────────────────────────────────────────────────────
GM: The Rusty Dragon's warmth envelops you as you push through the
heavy oak door. Amber lamplight flickers across worn wooden tables...
──────────────────────────────────────────────────────────────────────

Valeros> I approach the bartender and ask about rumors
→ Sending to Orchestrator: I approach the bartender and ask about rumors

──────────────────────────────────────────────────────────────────────
GM: Ameiko Kaijitsu looks up from polishing a glass, her dark eyes
assessing you with practiced ease. "Rumors?" she says with a slight
smile. "Depends on what kind you're after..."
──────────────────────────────────────────────────────────────────────

Valeros> quit
Farewell, adventurer!
```

### Single Command Mode

```bash
python test_client.py "I attack the goblin with my sword"
python test_client.py "I search the room for traps"
python test_client.py "I cast magic missile at the orc" --player Ezren
```

### Shell Script (Requires jq)

```bash
./test_orchestrator.sh "I look around"
./test_orchestrator.sh "I attack the goblin" "Valeros"
```

## Step 4: Understanding the Response

The Orchestrator will route your input through:

1. **Intent Agent** - Parses what you want to do
2. **Rules Agent** - Adjudicates mechanics (if applicable)
3. **Narrative Agent** - Generates player-facing description
4. (Optional) **Critic** - Reviews quality

You'll receive:
- **narrative**: Player-facing text (immersive description)
- **mechanics**: Behind-the-scenes details (DC, outcome, damage)
- **status**: Success, clarification_needed, etc.

## Step 5: Monitoring

Watch agent interactions:
```bash
# All logs
docker compose logs -f

# Specific agent
docker compose logs -f orchestrator
docker compose logs -f narrative

# Grep for errors
docker compose logs | grep ERROR
```

## Troubleshooting

### "ModuleNotFoundError: No module named 'ollama'"
- The `ollama` package is now included in requirements.txt
- Rebuild containers: `docker compose down && docker compose up --build`
- This happens if you built containers before the fix was applied

### "Connection refused" when connecting to Ollama
- Ollama must be running on your host machine
- Check: `curl http://localhost:11434/api/version`
- Start Ollama: `ollama serve`
- In Docker, use `host.docker.internal:11434` not `localhost:11434`

### "Connection refused" from test client
- Agents may still be starting up. Wait 30 seconds and try again.
- Check if containers are running: `docker compose ps`

### "LLM timeout" or slow responses
- First request to LLM may be slow (cold start)
- Check your LLM backend is accessible
- For Ollama: Ensure it's running and accessible from Docker

### "Clarification needed" loops
- Intent agent needs more specific input
- Try: "I attack the nearest goblin with my longsword" instead of "attack"

## Example Actions to Try

### Exploration
- "I search the room for hidden compartments"
- "I examine the strange runes on the wall"
- "I listen at the door for sounds"

### Social
- "I try to persuade the guard to let us pass"
- "I intimidate the bandit into revealing their plans"
- "I ask the innkeeper about the missing villagers"

### Combat
- "I attack the goblin with my sword"
- "I cast magic missile at the orc"
- "I take a defensive stance and ready my shield"

### Skills
- "I use Stealth to sneak past the guards"
- "I roll Perception to spot traps"
- "I use Disable Device on the locked chest"

## Next Steps

Once Foundry integration is ready:
1. The Foundry Bridge will handle player input from Foundry chat
2. Narrative output will appear in Foundry chat
3. Mechanics will update tokens (HP, conditions, initiative)
4. This test client can still be used for debugging

## Stopping the System

```bash
# Stop all agents
docker compose down

# Stop and remove volumes (fresh start)
docker compose down -v

# Stop but keep containers for quick restart
docker compose stop
```
