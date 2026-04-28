# Multi-Agent Token Tracking Setup

Track tokens across Claude Code, VS Code, Anti-Gravity, OpenClaw Hermes, and other agents.

## Architecture

```
┌─────────────────────────────────────────────────┐
│  Central Token Collector (localhost:8765)      │
│  - HTTP server                                  │
│  - Agent registry                               │
│  - Unified database                             │
└─────────────────────────────────────────────────┘
          ↑                    ↑                    ↑
    ┌─────┴─────┐      ┌──────┴──────┐      ┌─────┴─────┐
    │ Claude    │      │ VS Code     │      │ Anti-     │
    │ Code      │      │ Extension   │      │ Gravity   │
    │           │      │             │      │           │
    │ Local SDK │      │ Remote API  │      │ Remote    │
    │ patching  │      │ client      │      │ API       │
    └───────────┘      └─────────────┘      └───────────┘
```

## Quick Start (5 minutes)

### 1. Start Central Server

```bash
~/.claude/bin/tokens-server
```

Should output:
```
Token collector listening on localhost:8765
Health check: http://localhost:8765/health
```

### 2. Register Agents

```bash
# VS Code
tokens-agent register vscode

# Anti-Gravity
tokens-agent register antigravity

# OpenClaw Hermes
tokens-agent register openclawhermes
```

Each returns:
```
✅ Agent registered: vscode

Save these credentials securely:
  Agent ID:  <uuid>
  API Token: <token>

Add to agent config (~/.claude/token_tracker/agent_config.json):
{
  "collector_url": "http://localhost:8765",
  "agent_id": "<uuid>",
  "api_token": "<token>"
}
```

### 3. Configure Each Agent

**For VS Code Extension:**
1. Save agent config to `~/.claude/token_tracker/agent_config.json`
2. In extension code:
```python
from token_tracker import create_reporter_from_config

reporter = create_reporter_from_config(
    source_agent="vscode",
    source_type="extension"
)

# After Claude API call:
reporter.log_tokens(
    model="claude-opus-4-7",
    input_tokens=1000,
    output_tokens=2000,
    module="my.extension"
)
```

**For Anti-Gravity:**
1. Save agent config
2. Import and use RemoteTokenReporter

**For OpenClaw Hermes:**
1. Same process

### 4. View Unified Data

```bash
# All agent usage
tokens summary

# By agent
tokens-agent summary

# List agents
tokens-agent list
```

Output:
```
📊 Token Usage Summary
==================================================
Total Calls:     150
Total Tokens:    45.2K
Total Cost:      $2.1234

🤖 By Agent
--------------------------------------------------
claude-code                        25.5K     $1.2345
vscode                             12.3K     $0.6234
antigravity                         7.4K     $0.2655
```

## Integration Guides

### VS Code Extension

```python
# Extension code
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".claude"))
from token_tracker import create_reporter_from_config

# At startup
reporter = create_reporter_from_config("vscode", "extension")

# After any Claude API call
reporter.log_tokens(
    model="claude-opus-4-7",
    input_tokens=response.usage.input_tokens,
    output_tokens=response.usage.output_tokens,
    module="extension.chat",
    task_id="user-conversation",
)
```

### Anti-Gravity

```python
from token_tracker import RemoteTokenReporter

reporter = RemoteTokenReporter(
    collector_url="http://localhost:8765",
    agent_id="<registered-agent-id>",
    api_token="<api-token>",
    source_agent="antigravity",
    source_type="cloud"
)

# Log tokens
reporter.log_tokens(
    model="claude-sonnet-4-6",
    input_tokens=800,
    output_tokens=1200,
    module="inference",
    task_id="batch-job-123"
)
```

### Batch Logging (for polling/async)

```python
records = [
    {
        "model": "claude-opus-4-7",
        "input_tokens": 1000,
        "output_tokens": 2000,
        "module": "batch.process",
        "task_id": "job-1"
    },
    {
        "model": "claude-haiku-4-5",
        "input_tokens": 100,
        "output_tokens": 50,
        "module": "batch.process",
        "task_id": "job-2"
    }
]

reporter.batch_log(records)
```

## Management

### View Agents

```bash
tokens-agent list
```

### View Agent Summary

```bash
tokens-agent summary
```

### Enable/Disable Agent

```bash
tokens-agent disable vscode   # Stop logging from VS Code
tokens-agent enable vscode    # Resume logging
```

### Get Agent Credentials

Config saved at: `~/.claude/token_tracker/agents.db`

## API Reference

### Register Agent
```
POST /api/v1/agents/register
Content-Type: application/json

{
  "name": "vscode"
}

Response:
{
  "agent_id": "<uuid>",
  "api_token": "<secret>",
  "name": "vscode"
}
```

### Log Token

```
POST /api/v1/tokens
Authorization: Bearer <api_token>

{
  "agent_id": "<uuid>",
  "api_token": "<token>",
  "source_agent": "vscode",
  "source_type": "extension",
  "model": "claude-opus-4-7",
  "input_tokens": 1000,
  "output_tokens": 2000,
  "module": "extension.chat",
  "task_id": "user-123",
  "metadata": {...}
}

Response: 200 OK
{
  "record_id": "<uuid>"
}
```

### Batch Log

```
POST /api/v1/tokens/batch
{
  "agent_id": "<uuid>",
  "api_token": "<token>",
  "records": [...]
}
```

### Get Summary

```
GET /api/v1/summary

Response:
{
  "total": {
    "calls": 150,
    "tokens": 45200,
    "cost_usd": 2.1234
  },
  "by_agent": [...]
}
```

### List Agents

```
GET /api/v1/agents

Response:
{
  "agents": [
    {
      "id": "<uuid>",
      "name": "vscode",
      "created_at": "2026-04-27T00:00:00Z",
      "last_seen": "2026-04-27T01:23:45Z",
      "enabled": true
    },
    ...
  ]
}
```

## Storage

- **Tokens DB**: `~/.claude/token_tracker/tokens.db`
- **Agents DB**: `~/.claude/token_tracker/agents.db`
- **Config**: `~/.claude/token_tracker/agent_config.json`

## Security

- API tokens are hashed with SHA256
- Stored in separate database
- Each agent has unique token
- Tokens verified on every request

## Troubleshooting

**Server won't start?**
→ Check port 8765 is free: `lsof -i :8765`
→ Change port: `tokens-server --port 9000`

**Agent registration fails?**
→ Server must be running: `tokens-server`
→ Check agent name is unique

**No data from agent?**
→ Verify server is running: `curl http://localhost:8765/health`
→ Check credentials match registration
→ Check reporter.log_tokens() is called after API calls

**Wrong source_agent in logs?**
→ Set source_agent in RemoteTokenReporter init
→ Or pass to log_tokens() call

## Claude Code Integration

Claude Code still uses local patching (fast, zero config).

Remote agents report to central server.

Central server aggregates all data.

## Next: Deploy

For persistent server, use supervisor/systemd:

```bash
[Unit]
Description=Token Tracker Server
After=network.target

[Service]
Type=simple
User=youruser
ExecStart=/Users/s/.claude/bin/tokens-server --host 0.0.0.0 --port 8765
Restart=always

[Install]
WantedBy=multi-user.target
```

Then:
```bash
sudo systemctl enable token-tracker
sudo systemctl start token-tracker
```
