#!/usr/bin/env python3
"""
Test client for interacting with the Orchestrator agent.

Usage:
    python test_client.py "I attack the goblin with my sword"
    python test_client.py --interactive
"""

import argparse
import json
import sys
from http.client import HTTPConnection
from uuid import uuid4


def send_message_to_orchestrator(message: str, player_name: str = "TestPlayer") -> dict:
    """
    Send a message to the Orchestrator agent via A2A protocol.
    
    Args:
        message: Player input text
        player_name: Name of the player
        
    Returns:
        Response from the Orchestrator
    """
    # Build A2A envelope
    envelope = {
        "sender": "test_client",
        "recipient": "orchestrator",
        "type": "query",
        "correlation_id": str(uuid4()),
        "payload": {
            "player_name": player_name,
            "raw_input": message,
        }
    }
    
    # Serialize envelope as JSON text
    envelope_json = json.dumps(envelope)
    
    # Build JSON-RPC request with proper A2A message format
    message_id = str(uuid4())
    rpc_request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "message/send",
        "params": {
            "message": {
                "messageId": message_id,
                "role": "user",
                "parts": [{"type": "text", "text": envelope_json}],
            }
        },
    }
    
    # Send HTTP POST to Orchestrator
    conn = HTTPConnection("localhost", 9000, timeout=60)
    try:
        body = json.dumps(rpc_request)
        headers = {
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }
        
        print(f"\n→ Sending to Orchestrator: {message}")
        print("  (This may take a moment while the LLM processes...)\n")
        
        conn.request("POST", "/", body=body, headers=headers)
        response = conn.getresponse()
        response_body = response.read().decode("utf-8")
        
        if response.status != 200:
            print(f"❌ Error: HTTP {response.status}")
            print(response_body)
            return {}
        
        return json.loads(response_body)
    
    except Exception as e:
        print(f"❌ Connection error: {e}")
        print("\nIs the Orchestrator running?")
        print("Start it with: docker compose up orchestrator")
        return {}
    
    finally:
        conn.close()


def interactive_mode():
    """Run an interactive conversation loop."""
    print("=" * 70)
    print("Pathfinder 1E Autonomous GM - Test Client")
    print("=" * 70)
    print("\nCommands:")
    print("  Type your action and press Enter")
    print("  Type 'quit' or 'exit' to end")
    print("  Type 'help' for examples")
    print("\n" + "=" * 70)
    
    player_name = input("\nEnter your character name: ").strip() or "Adventurer"
    print(f"\nWelcome, {player_name}!\n")
    
    while True:
        try:
            user_input = input(f"{player_name}> ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\nFarewell, adventurer!")
                break
            
            if user_input.lower() == 'help':
                print("\nExample actions:")
                print("  - I look around the room")
                print("  - I attack the goblin")
                print("  - I search for traps")
                print("  - I ask the bartender about rumors")
                print("  - I cast magic missile at the orc")
                continue
            
            # Send to Orchestrator
            response = send_message_to_orchestrator(user_input, player_name)
            
            if response:
                # Parse the response
                result = response.get("result", {})
                
                # Display narrative
                if "narrative" in result:
                    print("\n" + "─" * 70)
                    print("GM:", result["narrative"])
                    print("─" * 70)
                
                # Display mechanics (optional)
                if "mechanics" in result:
                    mechanics = result["mechanics"]
                    if mechanics.get("outcome"):
                        print(f"\n[Outcome: {mechanics['outcome']}]")
                    if mechanics.get("details"):
                        print(f"[Details: {json.dumps(mechanics['details'], indent=2)}]")
                
                # Handle clarification requests
                if result.get("status") == "clarification_needed":
                    print(f"\n❓ GM needs clarification: {result.get('prompt')}")
            
            print()  # Blank line for readability
        
        except KeyboardInterrupt:
            print("\n\nFarewell, adventurer!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")


def single_action_mode(action: str, player_name: str):
    """Send a single action and display the result."""
    response = send_message_to_orchestrator(action, player_name)
    
    if response:
        # Extract the agent's response from artifacts
        result = response.get("result", {})
        artifacts = result.get("artifacts", [])
        
        print("\n" + "=" * 70)
        print("Response:")
        print("=" * 70)
        
        # Show the actual response text
        if artifacts:
            for artifact in artifacts:
                if artifact.get("name") == "agent_response":
                    parts = artifact.get("parts", [])
                    for part in parts:
                        if part.get("kind") == "text":
                            text = part.get("text", "")
                            print(text)
                            break
        else:
            # Fallback: show full JSON
            print(json.dumps(response, indent=2))
        
        print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Test client for Pathfinder 1E Autonomous GM"
    )
    parser.add_argument(
        "action",
        nargs="?",
        help="Player action (e.g., 'I attack the goblin')"
    )
    parser.add_argument(
        "-i", "--interactive",
        action="store_true",
        help="Run in interactive mode"
    )
    parser.add_argument(
        "-p", "--player",
        default="TestPlayer",
        help="Player character name"
    )
    
    args = parser.parse_args()
    
    if args.interactive:
        interactive_mode()
    elif args.action:
        single_action_mode(args.action, args.player)
    else:
        # Default to interactive if no arguments
        interactive_mode()


if __name__ == "__main__":
    main()
