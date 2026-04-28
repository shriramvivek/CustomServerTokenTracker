# Token Tracker

High-end token & cost tracker for Claude and multi-provider AI APIs. Transparent HTTP proxy intercepts all API calls, tracks tokens, costs, cache hits, and provides real-time dashboards & alerts.

**Track everything**: Anthropic, OpenRouter, OpenAI, Xynaa, Bedrock, Ollama.  
**Monitor across**: Claude Code, Anti-Gravity, OpenClaw Hermes, custom agents.  
**Real-time**: Live web dashboard, terminal CLI, desktop notifications, burn rate projections.

## Features

### 🎯 Core
- **Universal proxy** (port 9876) — intercepts all API calls transparently
- **Multi-provider** — Anthropic native API + OpenAI-compatible endpoints
- **Multi-agent** — VS Code, Anti-Gravity, OpenClaw, custom HTTP agents
- **SQLite database** — all tokens, costs, cache metrics, per-agent breakdown

### 📊 Dashboards
- **Web dashboard** (port 9877)
  - 6 KPI cards: all-time cost, today, last hour, cache savings, burn rate (24h avg), week
  - 30-day daily spend trend chart
  - By agent, by provider, model efficiency, by project tables
  - Live 50-call feed with cache badges
  - Real-time SSE updates (3s refresh)

- **Terminal CLI** (`tokens` command)
  - `summary` — usage overview by agent/provider/model
  - `burn` — burn rate & monthly projections
  - `watch` — live updating dashboard in terminal
  - `audit <module>` — deep dive on specific module
  - `alert` — configure budget & spike alerts
  - `export` — CSV export of all data

- **macOS app** (`TokenTracker.app`)
  - Launch from Spotlight or Applications
  - Auto-opens dashboard browser
  - Desktop notifications for budget thresholds

### 💰 Cost Tracking
- **Pricing tables** for all models (built-in or custom)
- **Cache-aware** — tracks prompt cache reads/writes, calculates cache savings
- **Per-agent attribution** — see which tool burned what
- **Per-project attribution** — tag calls with `X-Project` header
- **Session tracking** — isolate costs by session/task ID

### 🔔 Alerts
- **Budget threshold** — daily spend limit (default $5/day)
- **Spike detection** — alert on single call >5K tokens
- **Desktop notifications** — macOS system alerts
- **Auto-opens dashboard** on budget/spike alert

## Installation

### Prerequisites
- Python 3.8+
- macOS (10.13+) for app & notifications
- Ports 9876 (proxy), 9877 (dashboard) available

### Quick Start

```bash
git clone https://github.com/shriramvivek/CustomServerTokenTracker.git
cd CustomServerTokenTracker

pip install flask

# Start proxy
python3 -m token_tracker.proxy

# In another terminal, start dashboard
python3 -m token_tracker.dashboard

# Open dashboard
open http://localhost:9877
```

### Configure Providers

**Anthropic / Claude Code**
```bash
export ANTHROPIC_BASE_URL=http://localhost:9876
```

**OpenAI / OpenRouter**
```bash
export OPENAI_BASE_URL=http://localhost:9876/openai/v1
export OPENROUTER_BASE_URL=http://localhost:9876/openrouter/api/v1
```

**VS Code (Anti-Gravity)**
Edit `~/.antigravity/extensions/vscode/settings.json`:
```json
{
  "terminal.integrated.env.osx": {
    "ANTHROPIC_BASE_URL": "http://localhost:9876",
    "OPENAI_BASE_URL": "http://localhost:9876/openai/v1"
  },
  "claude.baseUrl": "http://localhost:9876"
}
```

## Usage

### CLI

```bash
tokens summary              # View overview
tokens list -n 50          # Show recent calls
tokens burn                # Burn rate & projections
tokens watch               # Live terminal dashboard
tokens alert --daily 10    # Set $10/day budget
```

### Web Dashboard

Navigate to **http://localhost:9877**

- KPIs: cost, budget %, burn rate, cache savings
- 30-day chart with daily spend
- Agent/provider/model breakdowns
- Live call feed (50 rows)

### macOS App

```bash
open ~/Applications/TokenTracker.app
```

Or search Spotlight: `Cmd+Space → Token Tracker`

## Database

SQLite database at `~/.claude/token_tracker/tokens.db`

Schema includes:
- Timestamp, model, input/output tokens, cost
- Source agent, provider, project
- Cache read/write tokens, savings
- Session/task/request IDs

## Architecture

| Component | Port | Purpose |
|-----------|------|---------|
| proxy.py | 9876 | HTTP interceptor, routes to upstreams |
| dashboard.py | 9877 | Flask web UI + SSE live updates |
| cli.py | — | Terminal CLI (summary, burn, watch, alert) |
| alerts.py | — | Budget/spike detection, notifications |
| collector.py | 8765 | Optional multi-agent HTTP API |

## Troubleshooting

```bash
# Proxy not intercepting
lsof -i :9876

# Dashboard won't load
lsof -i :9877

# No data in database
sqlite3 ~/.claude/token_tracker/tokens.db "SELECT COUNT(*) FROM tokens"

# Check alerts
cat ~/.claude/token_tracker/alerts.json
tokens alert --enable
```

## License

MIT

## Author

Custom token tracker for multi-agent, multi-provider AI workflows.
