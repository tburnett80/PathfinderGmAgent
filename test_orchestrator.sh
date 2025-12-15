#!/bin/bash
# Quick test script using curl
# Usage: ./test_orchestrator.sh "I attack the goblin"

ACTION="${1:-I look around the room}"
PLAYER="${2:-TestPlayer}"

echo "Sending action to Orchestrator: $ACTION"
echo "Player: $PLAYER"
echo ""

# Build A2A envelope
ENVELOPE=$(cat <<EOF
{
  "sender": "test_client",
  "recipient": "orchestrator",
  "type": "query",
  "correlation_id": "$(uuidgen)",
  "payload": {
    "player_name": "$PLAYER",
    "raw_input": "$ACTION"
  }
}
EOF
)

# Build JSON-RPC request
REQUEST=$(cat <<EOF
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "message/send",
  "params": {
    "message": {
      "role": "user",
      "content": [
        {
          "type": "text",
          "text": $(echo "$ENVELOPE" | jq -c .)
        }
      ]
    }
  }
}
EOF
)

# Send to Orchestrator
curl -X POST http://localhost:9000/ \
  -H "Content-Type: application/json" \
  -d "$REQUEST" \
  2>/dev/null | jq .

echo ""
echo "Done!"
