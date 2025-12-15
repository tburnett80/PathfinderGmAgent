"""
A2A Client Helper

Simple HTTP-based client for sending A2A messages between agents.
Uses only stdlib to avoid external A2A SDK dependencies.
"""

import json
import os
from http.client import HTTPConnection
from typing import Any
from urllib.parse import urlparse

from services.shared.a2a_envelope import A2AEnvelope


class A2AClient:
    """
    Minimal A2A client using stdlib HTTP.
    Sends JSON-RPC message/send requests.
    """

    def __init__(self, target_url: str):
        """
        Args:
            target_url: Full URL to target agent's A2A endpoint (e.g., http://narrative:9000/)
        """
        self.target_url = target_url
        parsed = urlparse(target_url)
        self.host = parsed.hostname or "localhost"
        self.port = parsed.port or 9000
        self.path = parsed.path or "/"

    def send_message(self, envelope: A2AEnvelope, timeout: int = 30) -> dict[str, Any]:
        """
        Send an A2A envelope to the target agent.

        Args:
            envelope: A2AEnvelope instance
            timeout: Request timeout in seconds

        Returns:
            Parsed JSON response from the agent

        Raises:
            Exception: On HTTP errors or invalid responses
        """
        # Serialize envelope as JSON text (A2A expects plain text payload)
        envelope_json = envelope.model_dump_json()

        # Build JSON-RPC message/send request
        rpc_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "content": [{"type": "text", "text": envelope_json}],
                }
            },
        }

        # Send HTTP POST
        conn = HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            body = json.dumps(rpc_request)
            headers = {
                "Content-Type": "application/json",
                "Content-Length": str(len(body)),
            }
            conn.request("POST", self.path, body=body, headers=headers)
            response = conn.getresponse()
            response_body = response.read().decode("utf-8")

            if response.status != 200:
                raise Exception(
                    f"A2A request failed: HTTP {response.status} - {response_body}"
                )

            return json.loads(response_body)
        finally:
            conn.close()


def get_agent_url(agent_name: str) -> str:
    """
    Helper to get agent URL from environment variables.
    
    Args:
        agent_name: Agent identifier (e.g., 'narrative', 'rules')
    
    Returns:
        Full URL to agent's A2A endpoint
    """
    env_var = f"{agent_name.upper()}_URL"
    url = os.getenv(env_var)
    if not url:
        raise ValueError(f"Environment variable {env_var} not set")
    return url
