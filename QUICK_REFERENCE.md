# Quick Reference

## Commands

```bash
tokens summary              # Cost overview
tokens list                 # Recent 100 calls
tokens list -n 20          # Last 20 calls
tokens list -m module      # Filter by module
tokens list -a agent       # Filter by agent
tokens list -t task        # Filter by task
tokens audit module        # Deep dive on module
tokens export file.csv     # Export to CSV
tokens test               # Verify system works
tokens clear              # Delete all data
```

## Status Right Now

```bash
tokens summary
```

Shows:
- Total calls, tokens, cost
- Top modules by cost
- Models used
- Agents active

## In Your Code

### Option 1: Auto (happens anyway)
No code needed. All API calls logged automatically.

### Option 2: Add context
```python
from token_tracker.decorators import set_context

set_context(task_id="feature-x", agent_id="team-name")
# Now logs will have context
```

### Option 3: Decorator
```python
from token_tracker.decorators import track_tokens

@track_tokens(task_id="feature-x", agent_id="team")
def my_function():
    pass
```

## Data Location

- **Database**: `~/.claude/token_tracker/tokens.db`
- **CLI**: `~/.claude/bin/tokens`
- **Package**: `~/.claude/token_tracker/`
- **Hook**: `~/.claude/hooks/startup-token-tracker.py`

## Disable

```bash
mv ~/.claude/hooks/startup-token-tracker.py ~/.claude/hooks/startup-token-tracker.py.bak
```

Restart Claude Code.

## Re-enable

```bash
mv ~/.claude/hooks/startup-token-tracker.py.bak ~/.claude/hooks/startup-token-tracker.py
```

Restart Claude Code.

## Models & Pricing

| Model | Input | Output |
|-------|-------|--------|
| Opus 4.7 | $15/M | $75/M |
| Sonnet 4.6 | $3/M | $15/M |
| Haiku 4.5 | $0.80/M | $4/M |

## Examples

View today's spend:
```bash
tokens summary
```

Who's using the most tokens:
```bash
tokens list | head -20
```

Cost per module:
```bash
tokens audit core  # Deep dive on 'core' module
```

Biggest features by cost:
```bash
tokens summary
# Look at "By Module"
```

Export for monthly accounting:
```bash
tokens export $(date +%Y-%m)_usage.csv
```

## Help

```bash
tokens --help
tokens summary --help
tokens list --help
```

## Troubleshooting

**"no records found"**
→ Run `tokens test` to verify system works

**Wrong costs?**
→ Token counts always accurate (from API)
→ Check pricing in `~/.claude/token_tracker/pricing.py`

**No data appearing?**
→ Make sure you're using `Anthropic()` client
→ Restart Claude Code after setup
→ Check hook loaded: console should say ✅

## More Info

- Full guide: `~/.claude/token_tracker/README.md`
- Integration: `~/.claude/token_tracker/INTEGRATION.md`
- Setup: `~/.claude/token_tracker/SETUP.md`
