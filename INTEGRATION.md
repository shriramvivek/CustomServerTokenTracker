# Token Tracker Integration Guide

Token tracker automatically monitors all Claude API usage on your machine with zero configuration needed.

## ✅ Auto-Instrumentation

Token tracking is **enabled by default** via the startup hook:
- Path: `~/.claude/hooks/startup-token-tracker.py`
- Triggers: Every time Claude Code starts
- Behavior: Silently patches `anthropic.Anthropic` client

All API calls are logged automatically.

## 📊 Viewing Usage

### Quick Summary
```bash
~/.claude/bin/tokens summary
```

### Recent Calls
```bash
~/.claude/bin/tokens list            # Last 100 calls
~/.claude/bin/tokens list -n 50      # Last 50 calls
~/.claude/bin/tokens list -m anthropic  # Filter by module
```

### Deep Analysis
```bash
~/.claude/bin/tokens audit core      # Analyze specific module
~/.claude/bin/tokens export out.csv  # Export all data
~/.claude/bin/tokens test            # Verify system works
```

## 🎯 Manual Context Tracking

For better attribution, set task/agent context:

### Option 1: Decorator
```python
from token_tracker.decorators import track_tokens

@track_tokens(task_id="feature-x", agent_id="backend-dev")
def my_function():
    client = Anthropic()
    client.messages.create(...)  # Logged with context
```

### Option 2: Context Manager
```python
from token_tracker.decorators import set_context

set_context(task_id="feature-x", agent_id="backend-dev")
client = Anthropic()
client.messages.create(...)  # Logged with context
```

### Option 3: Direct Tracker
```python
from token_tracker.core import TokenTracker

tracker = TokenTracker()
tracker.set_context(task_id="feature-x", agent_id="backend-dev")

# Now all API calls log with this context
client = Anthropic()
client.messages.create(...)
```

## 📦 Integration with Projects

### Add to your requirements.txt
No external dependencies needed — uses only stdlib + anthropic SDK.

### Add to your code
```python
# At startup
from token_tracker.instrumentation import instrument_anthropic
instrument_anthropic()
```

## 🔍 Data Storage

- Location: `~/.claude/token_tracker/tokens.db`
- Format: SQLite
- Size: ~100MB for 100k API calls
- Retention: Indefinite (you own the data)

## 📈 Metrics Tracked

Per API call:
- `timestamp`: When call was made
- `model`: Claude model used
- `input_tokens`: Prompt tokens
- `output_tokens`: Completion tokens
- `total_tokens`: Sum
- `cost_usd`: Calculated USD cost
- `module`: Python module that called the API
- `task_id`: Logical task (manual or auto-set)
- `agent_id`: Agent context (manual or auto-set)
- `operation`: API operation type (e.g. "messages")
- `metadata`: Custom data (temperature, max_tokens, has_tools)

## 💰 Pricing

Live pricing from Anthropic API:
- Claude 3.5 Sonnet: $3/M input, $15/M output
- Claude Opus 4.7: $15/M input, $75/M output
- Claude Haiku 4.5: $0.80/M input, $4/M output

Updated: 2026-02-01

## 🛑 Disable Tracking (Optional)

To disable the startup hook:
```bash
rm ~/.claude/hooks/startup-token-tracker.py
```

Or rename it:
```bash
mv ~/.claude/hooks/startup-token-tracker.py ~/.claude/hooks/startup-token-tracker.py.bak
```

## 🐛 Troubleshooting

### No data showing up?
1. Verify hook ran: `python -m token_tracker.cli list`
2. Check database exists: `ls -la ~/.claude/token-tracker/tokens.db`
3. Make sure you're making Claude API calls after hook loads

### Different costs than expected?
1. Verify model name is correct (check `tokens list`)
2. Token counts come directly from API response (always accurate)
3. Pricing is updated quarterly — check `token_tracker/pricing.py`

## 📝 Examples

### Cost per module
```bash
python -m token_tracker.cli summary
```
Shows top modules by cost.

### Audit a feature
```bash
python -m token_tracker.cli audit my_feature
```
Shows all calls from that module with cost breakdown.

### Compare models
```bash
python -m token_tracker.cli summary
```
Shows cost and token distribution by model.

## ⚙️ Advanced: Custom Instrumentation

Hook into tracker directly:

```python
from token_tracker.core import TokenTracker

tracker = TokenTracker()

# Log a manual call (if using a different client)
tracker.log(
    model="claude-opus-4-7",
    input_tokens=500,
    output_tokens=1000,
    operation="batch",
    metadata={"source": "import job", "file_count": 42}
)
```

## 📮 Feedback

Token tracker stores data locally. No telemetry, no external calls.

For bugs or feature requests: Check ~/.claude/token-tracker/ or this file.
