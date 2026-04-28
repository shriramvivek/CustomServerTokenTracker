from dataclasses import dataclass
from typing import Optional, Dict, Any


@dataclass
class TokenRecord:
    id: str
    timestamp: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float
    module: str
    task_id: str
    agent_id: str
    operation: str
    metadata: Dict[str, Any]
    session_id: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "cost_usd": self.cost_usd,
            "module": self.module,
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "operation": self.operation,
            "metadata": self.metadata,
            "session_id": self.session_id,
        }
