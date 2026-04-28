"""Central token collector server for multi-agent tracking"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List
import secrets
import hashlib

DB_PATH = Path.home() / ".claude" / "token_tracker" / "tokens.db"
AGENTS_DB_PATH = Path.home() / ".claude" / "token_tracker" / "agents.db"


class TokenCollector:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init_dbs()
        return cls._instance

    def _init_dbs(self):
        # Main tokens DB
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
                session_id TEXT,
                source_agent TEXT,
                source_type TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_timestamp ON tokens(timestamp)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_module ON tokens(module)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_task ON tokens(task_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_agent ON tokens(agent_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_source_agent ON tokens(source_agent)")
        conn.commit()
        conn.close()

        # Agent registry DB
        conn = sqlite3.connect(AGENTS_DB_PATH)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY,
                name TEXT UNIQUE,
                api_token_hash TEXT,
                created_at TEXT,
                last_seen TEXT,
                enabled BOOLEAN
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_stats (
                agent_id TEXT,
                date TEXT,
                call_count INTEGER,
                token_count INTEGER,
                cost_usd REAL,
                PRIMARY KEY (agent_id, date)
            )
        """)
        conn.commit()
        conn.close()

    def register_agent(self, name: str) -> Dict[str, str]:
        """Register new agent, return API token"""
        agent_id = str(uuid.uuid4())
        api_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(api_token.encode()).hexdigest()

        conn = sqlite3.connect(AGENTS_DB_PATH)
        try:
            conn.execute(
                """
                INSERT INTO agents (id, name, api_token_hash, created_at, last_seen, enabled)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    agent_id,
                    name,
                    token_hash,
                    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z",
                    datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z",
                    True,
                ),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            conn.close()
            raise ValueError(f"Agent '{name}' already registered")
        finally:
            conn.close()

        return {"agent_id": agent_id, "api_token": api_token, "name": name}

    def verify_agent(self, agent_id: str, api_token: str) -> bool:
        """Verify agent credentials"""
        token_hash = hashlib.sha256(api_token.encode()).hexdigest()

        conn = sqlite3.connect(AGENTS_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id FROM agents WHERE id = ? AND api_token_hash = ? AND enabled = 1",
            (agent_id, token_hash),
        )
        result = cursor.fetchone()
        conn.close()

        return result is not None

    def log_remote(
        self,
        agent_id: str,
        source_agent: str,
        source_type: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        operation: str = "messages",
        module: str = "unknown",
        task_id: str = "default",
        metadata: Dict[str, Any] = None,
    ) -> str:
        """Log token usage from remote agent"""
        record_id = str(uuid.uuid4())
        session_id = str(uuid.uuid4())

        # Calculate cost
        pricing = {
            "claude-opus-4-7": {"input": 15, "output": 75},
            "claude-sonnet-4-6": {"input": 3, "output": 15},
            "claude-haiku-4-5-20251001": {"input": 0.80, "output": 4},
            "claude-haiku-4-5": {"input": 0.80, "output": 4},
        }
        price = pricing.get(model, {"input": 0, "output": 0})
        input_cost = (input_tokens / 1_000_000) * price["input"]
        output_cost = (output_tokens / 1_000_000) * price["output"]
        total_cost = input_cost + output_cost

        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            """
            INSERT INTO tokens VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z",
                model,
                input_tokens,
                output_tokens,
                input_tokens + output_tokens,
                round(total_cost, 6),
                module,
                task_id,
                agent_id,
                operation,
                json.dumps(metadata or {}),
                session_id,
                source_agent,
                source_type,
            ),
        )
        conn.commit()
        conn.close()

        # Update agent stats
        self._update_agent_stats(agent_id, input_tokens + output_tokens, total_cost)

        return record_id

    def _update_agent_stats(self, agent_id: str, tokens: int, cost: float):
        """Update agent daily stats"""
        today = datetime.utcnow().date().isoformat()

        conn = sqlite3.connect(AGENTS_DB_PATH)
        cursor = conn.cursor()

        cursor.execute(
            """
            INSERT OR IGNORE INTO agent_stats (agent_id, date, call_count, token_count, cost_usd)
            VALUES (?, ?, 0, 0, 0)
            """,
            (agent_id, today),
        )

        cursor.execute(
            """
            UPDATE agent_stats
            SET call_count = call_count + 1,
                token_count = token_count + ?,
                cost_usd = cost_usd + ?
            WHERE agent_id = ? AND date = ?
            """,
            (tokens, cost, agent_id, today),
        )

        conn.commit()
        conn.close()

    def get_agent_summary(self, agent_id: str = None) -> Dict[str, Any]:
        """Get summary for one or all agents"""
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        if agent_id:
            cursor.execute(
                """
                SELECT
                    source_agent,
                    COUNT(*),
                    SUM(total_tokens),
                    SUM(cost_usd)
                FROM tokens
                WHERE source_agent = ?
                GROUP BY source_agent
                """,
                (agent_id,),
            )
        else:
            cursor.execute(
                """
                SELECT
                    source_agent,
                    COUNT(*),
                    SUM(total_tokens),
                    SUM(cost_usd)
                FROM tokens
                GROUP BY source_agent
                ORDER BY SUM(cost_usd) DESC
                """
            )

        results = cursor.fetchall()
        conn.close()

        agents = []
        total_calls = 0
        total_tokens = 0
        total_cost = 0

        for source_agent, calls, tokens, cost in results:
            if calls:
                agents.append(
                    {
                        "agent": source_agent,
                        "calls": calls,
                        "tokens": tokens or 0,
                        "cost": round(cost or 0, 4),
                    }
                )
                total_calls += calls
                total_tokens += tokens or 0
                total_cost += cost or 0

        return {
            "total": {
                "calls": total_calls,
                "tokens": total_tokens,
                "cost_usd": round(total_cost, 4),
            },
            "by_agent": agents,
        }

    def get_all_agents(self) -> List[Dict[str, Any]]:
        """List all registered agents"""
        conn = sqlite3.connect(AGENTS_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, name, created_at, last_seen, enabled FROM agents ORDER BY name"
        )
        agents = []
        for agent_id, name, created, last_seen, enabled in cursor.fetchall():
            agents.append(
                {
                    "id": agent_id,
                    "name": name,
                    "created_at": created,
                    "last_seen": last_seen,
                    "enabled": bool(enabled),
                }
            )
        conn.close()
        return agents
