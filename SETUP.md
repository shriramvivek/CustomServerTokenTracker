# Token Tracker Setup

## Installation

Token tracker is already installed at `~/.claude/token_tracker/` and ready to use.

### Prerequisites
- Python 3.8+
- `anthropic` package (optional — tracking works without it, but won't log API calls)

```bash
pip install anthropic
```

## Verification

### Test the System
```bash
~/.claude/bin/tokens test
```

Should output:
```
🧪 Testing token tracker...
✅ Test data logged

📊 Token Usage Summary
==================================================
Total Calls:     2
...
```

### View Database
```bash
~/.claude/bin/tokens summary    # Live usage stats
~/.claude/bin/tokens list       # Recent calls
```

## Auto-Initialization

Token tracker automatically initializes via startup hook:
- **Hook**: `~/.claude/hooks/startup-token-tracker.py`
- **When**: Every time Claude Code starts
- **Action**: Patches Anthropic SDK to log all API calls

### Verify Hook Loaded
Check Claude Code console — you should see:
```
✅ Token tracker initialized
```

If you don't see this, check:
1. Hook file exists: `ls ~/.claude/hooks/startup-token-tracker.py`
2. File is executable: `ls -l ~/.claude/hooks/startup-token-tracker.py`
3. Restart Claude Code to reload hooks

## Manual Integration

For code outside Claude Code, add one line at startup:

```python
from token_tracker.instrumentation import instrument_anthropic
instrument_anthropic()
```

Then all Claude API calls will be logged automatically.

## Usage Examples

```bash
# See usage summary
~/.claude/bin/tokens summary

# List last 50 calls
~/.claude/bin/tokens list -n 50

# Find most expensive module
~/.claude/bin/tokens summary | grep "By Module"

# Audit a specific module
~/.claude/bin/tokens audit anthropic

# Export all data for analysis
~/.claude/bin/tokens export usage.csv
```

## Troubleshooting

### "No module named token_tracker"
Ensure `~/.claude/token_tracker/` exists and has `__init__.py`:
```bash
ls ~/.claude/token_tracker/__init__.py
```

### Hook not loading
Check `.claude/hooks/` directory:
```bash
ls -la ~/.claude/hooks/
```

If missing, symlink to startup hook:
```bash
ln -s ~/.claude/token_tracker/hooks/startup-token-tracker.py ~/.claude/hooks/
```

### No data showing up
1. Make sure you're making Claude API calls (Anthropic SDK calls)
2. Check that the Anthropic SDK is patched by logging something:
   ```bash
   ~/.claude/bin/tokens test
   ```
3. Verify database exists:
   ```bash
   ls -la ~/.claude/token_tracker/tokens.db
   ```

## Uninstall

To remove token tracking:
```bash
# Disable the hook (reversible)
mv ~/.claude/hooks/startup-token-tracker.py ~/.claude/hooks/startup-token-tracker.py.bak

# Optionally delete the data
rm ~/.claude/token_tracker/tokens.db

# Optionally delete the entire package (not recommended)
# rm -rf ~/.claude/token_tracker/
```

## Next Steps

- Read [INTEGRATION.md](INTEGRATION.md) for detailed usage
- Read [README.md](README.md) for feature overview
- See [..//TOKEN_TRACKER_PRD.md](/Users/s/TOKEN_TRACKER_PRD.md) for architecture

## Support

Token tracker stores data locally. No telemetry, no external calls, no tracking beyond what you see.

If you have issues:
1. Check this file
2. Check INTEGRATION.md
3. Run `~/.claude/bin/tokens test` to verify system works
4. Check database file exists: `ls ~/.claude/token_tracker/tokens.db`
