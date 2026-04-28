"""Remote token reporter for external agents (VS Code, Anti-Gravity, etc)"""

import requests
import json
from typing import Dict, Any, Optional
from pathlib import Path


class RemoteTokenReporter:
    """Report token usage to central collector from external agents"""

    def __init__(
        self,
        collector_url: str,
        agent_id: str,
        api_token: str,
        source_agent: str,
        source_type: str,
    ):
        """
        Initialize remote reporter.

        Args:
            collector_url: URL of token collector (e.g., http://localhost:8765)
            agent_id: Agent ID from registration
            api_token: API token from registration
            source_agent: Name of calling agent (VS Code, Anti-Gravity, etc)
            source_type: Type (vscode, extension, cloud, hermes, etc)
        """
        self.collector_url = collector_url.rstrip("/")
        self.agent_id = agent_id
        self.api_token = api_token
        self.source_agent = source_agent
        self.source_type = source_type

    def log_tokens(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        operation: str = "messages",
        module: str = "unknown",
        task_id: str = "default",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Log token usage to central collector"""
        try:
            response = requests.post(
                f"{self.collector_url}/api/v1/tokens",
                json={
                    "agent_id": self.agent_id,
                    "api_token": self.api_token,
                    "source_agent": self.source_agent,
                    "source_type": self.source_type,
                    "model": model,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "operation": operation,
                    "module": module,
                    "task_id": task_id,
                    "metadata": metadata or {},
                },
                timeout=5,
            )
            return response.status_code == 200
        except Exception:
            return False

    def batch_log(
        self, records: list
    ) -> bool:
        """Log multiple token usage records at once"""
        try:
            response = requests.post(
                f"{self.collector_url}/api/v1/tokens/batch",
                json={
                    "agent_id": self.agent_id,
                    "api_token": self.api_token,
                    "records": records,
                },
                timeout=10,
            )
            return response.status_code == 200
        except Exception:
            return False


def load_agent_credentials(config_file: Optional[str] = None) -> Dict[str, str]:
    """Load agent credentials from config file"""
    if config_file is None:
        config_file = str(Path.home() / ".claude" / "token_tracker" / "agent_config.json")

    try:
        with open(config_file) as f:
            return json.load(f)
    except FileNotFoundError:
        raise ValueError(f"Agent config not found: {config_file}")


def create_reporter_from_config(
    source_agent: str, source_type: str, config_file: Optional[str] = None
) -> RemoteTokenReporter:
    """Create reporter from config file"""
    creds = load_agent_credentials(config_file)
    return RemoteTokenReporter(
        collector_url=creds["collector_url"],
        agent_id=creds["agent_id"],
        api_token=creds["api_token"],
        source_agent=source_agent,
        source_type=source_type,
    )
