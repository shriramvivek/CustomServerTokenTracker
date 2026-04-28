"""Cost alerts and budget management"""

import json
import os
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path

CONFIG_PATH = Path.home() / ".claude" / "token_tracker" / "alerts.json"
DB_PATH = Path.home() / ".claude" / "token_tracker" / "tokens.db"

DEFAULT_CONFIG = {
    "daily_budget_usd": 5.0,
    "session_budget_usd": 2.0,
    "alert_on_spike": True,
    "spike_threshold_tokens": 5000,
    "notify_desktop": True,
    "last_daily_alert": None,
    "enabled": True,
}


def load_config() -> dict:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
            # Fill in missing keys with defaults
            for k, v in DEFAULT_CONFIG.items():
                cfg.setdefault(k, v)
            return cfg
    return DEFAULT_CONFIG.copy()


def save_config(cfg: dict):
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)


def get_daily_cost() -> float:
    if not DB_PATH.exists():
        return 0.0
    today = datetime.now(timezone.utc).date().isoformat()
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
        (today + "T00:00:00Z",)
    ).fetchone()
    conn.close()
    return row[0] or 0.0


def get_session_cost(session_id: str) -> float:
    if not DB_PATH.exists():
        return 0.0
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute(
        "SELECT SUM(cost_usd) FROM tokens WHERE session_id = ?",
        (session_id,)
    ).fetchone()
    conn.close()
    return row[0] or 0.0


def notify(title: str, message: str, sound: bool = True, open_dashboard: bool = True):
    """Send macOS desktop notification + open dashboard"""
    try:
        # Open dashboard in default browser
        if open_dashboard:
            subprocess.Popen(["open", "http://localhost:9877"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Escape quotes in message for osascript
        msg_escaped = message.replace('"', '\\"')
        script = f'display notification "{msg_escaped}" with title "{title}"'
        if sound:
            script += ' sound name "Ping"'
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=3)
    except Exception:
        pass


def check_alerts(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost: float,
    source_agent: str,
):
    """Check and fire alerts after each API call"""
    cfg = load_config()
    if not cfg.get("enabled"):
        return

    today = datetime.now(timezone.utc).date().isoformat()
    daily_cost = get_daily_cost()

    # Daily budget alert
    budget = cfg.get("daily_budget_usd", 5.0)
    last_alert = cfg.get("last_daily_alert")

    if daily_cost >= budget and last_alert != today:
        msg = f"${daily_cost:.2f} spent today (budget: ${budget:.2f})"
        notify("⚠️ Token Budget Exceeded", msg)
        print(f"\n🔔 ALERT: {msg}")
        cfg["last_daily_alert"] = today
        save_config(cfg)

    # Spike alert: single call burned too many tokens
    total_call = input_tokens + output_tokens
    spike_threshold = cfg.get("spike_threshold_tokens", 5000)
    if cfg.get("alert_on_spike") and total_call >= spike_threshold:
        msg = f"{source_agent} burned {total_call:,} tokens (${cost:.4f}) in one call ({model})"
        notify("🔥 Token Spike", msg, sound=False)
        print(f"\n🔔 SPIKE: {msg}")

    # 80% budget warning (once per day)
    if daily_cost >= budget * 0.8 and last_alert != today and daily_cost < budget:
        msg = f"80% of daily budget used: ${daily_cost:.2f} / ${budget:.2f}"
        notify("⚡ Token Budget Warning", msg, sound=False)
