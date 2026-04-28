import sqlite3
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional, Dict, Any, List
from functools import wraps
import inspect

from .models import TokenRecord
from .pricing import get_pricing


DB_PATH = Path.home() / ".claude" / "token-tracker" / "tokens.db"


class TokenTracker:
    _instance = None
    _lock = threading.Lock()
    _context = threading.local()

    PRICING = {
        "claude-opus-4-7": {"input": 15, "output": 75},
        "claude-sonnet-4-6": {"input": 3, "output": 15},
        "claude-haiku-4-5-20251001": {"input": 0.80, "output": 4},
    }

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init_db()
        return cls._instance

    def _init_db(self):
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tokens (
                id TEXT PRIMARY KEY,
                timestamp TEXT,
                model TEXT,
                input_tokens INTEGER,
                output_tokens INTEGER,
                total_tokens INTEGER,
                cost_usd REAL,
                module TEXT,
                task_id TEXT,
                agent_id TEXT,
                operation TEXT,
                metadata TEXT,
                session_id TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_timestamp ON tokens(timestamp)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_module ON tokens(module)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_task ON tokens(task_id)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_agent ON tokens(agent_id)
        """)
        conn.commit()
        conn.close()
        self._session_id = str(uuid.uuid4())

    def log(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
        operation: str = "messages",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TokenRecord:
        module = self._get_caller_module()
        task_id = getattr(self._context, "task_id", "default")
        agent_id = getattr(self._context, "agent_id", "unknown")

        # Get pricing
        pricing = self.PRICING.get(model, {"input": 0, "output": 0})
        input_cost = (input_tokens / 1_000_000) * pricing["input"]
        output_cost = (output_tokens / 1_000_000) * pricing["output"]
        total_cost = input_cost + output_cost

        record = TokenRecord(
            id=str(uuid.uuid4()),
            timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            cost_usd=round(total_cost, 6),
            module=module,
            task_id=task_id,
            agent_id=agent_id,
            operation=operation,
            metadata=metadata or {},
            session_id=self._session_id,
        )

        self._persist(record)
        return record

    def _persist(self, record: TokenRecord):
        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT INTO tokens VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.id,
                record.timestamp,
                record.model,
                record.input_tokens,
                record.output_tokens,
                record.total_tokens,
                record.cost_usd,
                record.module,
                record.task_id,
                record.agent_id,
                record.operation,
                json.dumps(record.metadata),
                record.session_id,
            ),
        )
        conn.commit()
        conn.close()

    def _get_caller_module(self) -> str:
        stack = inspect.stack()
        for frame_info in stack[2:]:
            module = frame_info.frame.f_globals.get("__name__", "unknown")
            if "token_tracker" not in module:
                return module
        return "unknown"

    def set_context(self, task_id: Optional[str] = None, agent_id: Optional[str] = None):
        if task_id:
            self._context.task_id = task_id
        if agent_id:
            self._context.agent_id = agent_id

    def get_summary(self) -> Dict[str, Any]:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # Total summary
        cursor.execute(
            "SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens"
        )
        call_count, total_tokens, total_cost = cursor.fetchone()

        # By module
        cursor.execute(
            """
            SELECT module, COUNT(*), SUM(total_tokens), SUM(cost_usd)
            FROM tokens GROUP BY module ORDER BY SUM(cost_usd) DESC
            """
        )
        by_module = [
            {"module": m, "calls": c, "tokens": t, "cost": round(cost, 4)}
            for m, c, t, cost in cursor.fetchall()
        ]

        # By model
        cursor.execute(
            """
            SELECT model, COUNT(*), SUM(total_tokens), SUM(cost_usd)
            FROM tokens GROUP BY model ORDER BY SUM(cost_usd) DESC
            """
        )
        by_model = [
            {"model": m, "calls": c, "tokens": t, "cost": round(cost, 4)}
            for m, c, t, cost in cursor.fetchall()
        ]

        # By agent
        cursor.execute(
            """
            SELECT agent_id, COUNT(*), SUM(total_tokens), SUM(cost_usd)
            FROM tokens GROUP BY agent_id ORDER BY SUM(cost_usd) DESC
            """
        )
        by_agent = [
            {"agent_id": a, "calls": c, "tokens": t, "cost": round(cost, 4)}
            for a, c, t, cost in cursor.fetchall()
        ]

        conn.close()

        return {
            "summary": {
                "total_calls": call_count or 0,
                "total_tokens": total_tokens or 0,
                "total_cost_usd": round(total_cost or 0, 4),
            },
            "by_module": by_module,
            "by_model": by_model,
            "by_agent": by_agent,
        }

    def get_records(
        self,
        module: Optional[str] = None,
        agent_id: Optional[str] = None,
        task_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        query = "SELECT * FROM tokens WHERE 1=1"
        params = []

        if module:
            query += " AND module LIKE ?"
            params.append(f"%{module}%")
        if agent_id:
            query += " AND agent_id = ?"
            params.append(agent_id)
        if task_id:
            query += " AND task_id = ?"
            params.append(task_id)

        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        cursor.execute(query, params)
        records = [dict(row) for row in cursor.fetchall()]

        for record in records:
            if record["metadata"]:
                record["metadata"] = json.loads(record["metadata"])

        conn.close()
        return records

    def export_csv(self, filepath: str):
        import csv

        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM tokens ORDER BY timestamp DESC")

        rows = cursor.fetchall()
        cols = [desc[0] for desc in cursor.description]

        with open(filepath, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for row in rows:
                writer.writerow(row)

        conn.close()
