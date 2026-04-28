"""Live token usage dashboard — refreshes every 2 seconds"""

import os
import sqlite3
import time
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

DB_PATH = Path.home() / ".claude" / "token_tracker" / "tokens.db"

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RED    = "\033[91m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
BLUE   = "\033[94m"
CYAN   = "\033[96m"
WHITE  = "\033[97m"


def fmt_tok(n):
    if n is None: return "—"
    n = int(n)
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 1_000:     return f"{n/1_000:.1f}K"
    return str(n)


def fmt_cost(c):
    if c is None: return "$0.0000"
    return f"${float(c):.4f}"


def get_stats():
    if not DB_PATH.exists():
        return None

    conn = sqlite3.connect(DB_PATH)
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    hour_ago = (now - timedelta(hours=1)).isoformat()
    session_start = (now - timedelta(hours=24)).isoformat()

    def q(sql, *args):
        return conn.execute(sql, args).fetchone()

    def qa(sql, *args):
        return conn.execute(sql, args).fetchall()

    # All-time
    total = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens")

    # Today
    today_row = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
                  today + "T00:00:00Z")

    # Last hour
    hour_row = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
                 hour_ago)

    # Last 5 calls
    recent = qa("""
        SELECT timestamp, model, input_tokens, output_tokens, total_tokens, cost_usd, source_agent, source_type
        FROM tokens ORDER BY timestamp DESC LIMIT 5
    """)

    # By agent today
    by_agent = qa("""
        SELECT source_agent, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens WHERE timestamp >= ?
        GROUP BY source_agent ORDER BY SUM(cost_usd) DESC
    """, today + "T00:00:00Z")

    # By provider today
    by_provider = qa("""
        SELECT source_type, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens WHERE timestamp >= ?
        GROUP BY source_type ORDER BY SUM(cost_usd) DESC
    """, today + "T00:00:00Z")

    # Burn rate: tokens per minute (last 10 min)
    ten_min_ago = (now - timedelta(minutes=10)).isoformat()
    burn_row = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
                 ten_min_ago)

    conn.close()

    return {
        "total": total,
        "today": today_row,
        "hour": hour_row,
        "recent": recent,
        "by_agent": by_agent,
        "by_provider": by_provider,
        "burn": burn_row,
        "now": now,
    }


def render(stats, budget_usd=5.0):
    os.system("clear")
    now = stats["now"]
    total = stats["total"]
    today_row = stats["today"]
    hour_row = stats["hour"]
    burn = stats["burn"]

    total_calls   = total[0] or 0
    total_toks    = total[1] or 0
    total_cost    = total[2] or 0

    today_calls   = today_row[0] or 0
    today_toks    = today_row[1] or 0
    today_cost    = today_row[2] or 0

    hour_calls    = hour_row[0] or 0
    hour_toks     = hour_row[1] or 0
    hour_cost     = hour_row[2] or 0

    # Burn rate (per minute over last 10 min)
    burn_toks     = burn[1] or 0
    burn_cost     = burn[2] or 0
    tpm           = burn_toks / 10.0
    cpm           = burn_cost / 10.0
    monthly_proj  = cpm * 60 * 24 * 30

    budget_pct    = (today_cost / budget_usd * 100) if budget_usd else 0
    bar_filled    = min(int(budget_pct / 5), 20)
    bar_empty     = 20 - bar_filled
    budget_color  = RED if budget_pct >= 100 else YELLOW if budget_pct >= 80 else GREEN
    bar           = budget_color + "█" * bar_filled + DIM + "░" * bar_empty + RESET

    width = 70

    print(f"{BOLD}{CYAN}{'━' * width}{RESET}")
    print(f"{BOLD}{CYAN}  🔥 TOKEN TRACKER   {RESET}{DIM}live · {now.strftime('%H:%M:%S UTC')}{RESET}")
    print(f"{BOLD}{CYAN}{'━' * width}{RESET}")
    print()

    # All-time
    print(f"{BOLD}ALL TIME{RESET}   {fmt_tok(total_toks)} tokens   {BOLD}{fmt_cost(total_cost)}{RESET}   ({total_calls:,} calls)")
    print()

    # Today
    print(f"{BOLD}TODAY{RESET}      {fmt_tok(today_toks)} tokens   {BOLD}{budget_color}{fmt_cost(today_cost)}{RESET}   ({today_calls} calls)")
    print(f"  Budget  [{bar}] {budget_pct:.0f}% of ${budget_usd:.0f}/day")
    print()

    # Last hour
    print(f"{BOLD}LAST HOUR{RESET}  {fmt_tok(hour_toks)} tokens   {fmt_cost(hour_cost)}   ({hour_calls} calls)")
    print()

    # Burn rate
    print(f"{BOLD}BURN RATE{RESET}  {tpm:,.0f} tok/min   {fmt_cost(cpm)}/min   → {YELLOW}${monthly_proj:.0f}/month{RESET} if sustained")
    print()

    print(f"{DIM}{'─' * width}{RESET}")

    # By agent (today)
    if stats["by_agent"]:
        print(f"\n{BOLD}BY AGENT (today){RESET}")
        for agent, calls, toks, cost in stats["by_agent"][:6]:
            bar_w = int((cost or 0) / max(today_cost, 0.0001) * 20)
            mini_bar = GREEN + "▇" * bar_w + RESET
            print(f"  {str(agent):<28} {fmt_tok(toks):>8}  {BOLD}{fmt_cost(cost)}{RESET}  {mini_bar}")

    # By provider (today)
    if stats["by_provider"]:
        print(f"\n{BOLD}BY PROVIDER (today){RESET}")
        for ptype, calls, toks, cost in stats["by_provider"][:6]:
            print(f"  {str(ptype):<28} {fmt_tok(toks):>8}  {BOLD}{fmt_cost(cost)}{RESET}")

    # Recent calls
    if stats["recent"]:
        print(f"\n{BOLD}RECENT CALLS{RESET}")
        print(f"  {DIM}{'Time':<10} {'Model':<28} {'In':>6} {'Out':>6} {'Cost':>9} {'Source':<20}{RESET}")
        print(f"  {DIM}{'─'*10} {'─'*28} {'─'*6} {'─'*6} {'─'*9} {'─'*20}{RESET}")
        for ts, model, in_t, out_t, total_t, cost, agent, ptype in stats["recent"]:
            t = ts[11:19] if ts else "?"
            m = str(model)[:27]
            a = f"{str(agent)[:12]}({str(ptype)[:8]})"[:20]
            cost_str = fmt_cost(cost)
            print(f"  {t:<10} {m:<28} {fmt_tok(in_t):>6} {fmt_tok(out_t):>6} {BOLD}{cost_str:>9}{RESET} {a:<20}")

    print()
    print(f"{DIM}  Refreshing every 2s · Ctrl+C to quit · `tokens summary` for full report{RESET}")


def watch(budget_usd=5.0, interval=2):
    try:
        while True:
            stats = get_stats()
            if stats:
                render(stats, budget_usd)
            else:
                print("Waiting for data... (make some API calls)")
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nExiting watch mode.")
        sys.exit(0)
