#!/usr/bin/env python3
"""Token tracker CLI"""

import argparse
import json
import sys
from pathlib import Path
from .core import TokenTracker


def format_cost(cost):
    return f"${cost:.4f}"


def format_tokens(tokens):
    if tokens is None:
        return "0"
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.1f}M"
    if tokens >= 1_000:
        return f"{tokens / 1_000:.1f}K"
    return str(tokens)


def cmd_summary(args):
    import sqlite3
    from pathlib import Path

    db = Path.home() / ".claude" / "token_tracker" / "tokens.db"
    if not db.exists():
        print("No data yet. Make some API calls first.")
        return

    conn = sqlite3.connect(db)

    # Total
    row = conn.execute("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens").fetchone()
    total_calls, total_tokens, total_cost = row[0] or 0, row[1] or 0, row[2] or 0

    print("\n📊 Token Usage Summary")
    print("=" * 65)
    print(f"Total Calls:     {total_calls:,}")
    print(f"Total Tokens:    {format_tokens(total_tokens)}")
    print(f"Total Cost:      {format_cost(total_cost)}")
    print()

    # By source_agent (which app/tool made the call)
    rows = conn.execute("""
        SELECT source_agent, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens GROUP BY source_agent ORDER BY SUM(cost_usd) DESC
    """).fetchall()
    if rows:
        print("🖥️  By Source Agent (which tool)")
        print("-" * 65)
        for agent, calls, toks, cost in rows:
            print(f"  {str(agent):<30} {calls:>6} calls  {format_tokens(toks):>8}  {format_cost(cost or 0):>10}")
        print()

    # By source_type (which API provider)
    rows = conn.execute("""
        SELECT source_type, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens GROUP BY source_type ORDER BY SUM(cost_usd) DESC
    """).fetchall()
    if rows:
        print("🌐 By Provider (which API)")
        print("-" * 65)
        for ptype, calls, toks, cost in rows:
            print(f"  {str(ptype):<30} {calls:>6} calls  {format_tokens(toks):>8}  {format_cost(cost or 0):>10}")
        print()

    # By model
    rows = conn.execute("""
        SELECT model, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens GROUP BY model ORDER BY SUM(cost_usd) DESC LIMIT 15
    """).fetchall()
    if rows:
        print("🤖 By Model")
        print("-" * 65)
        for model, calls, toks, cost in rows:
            print(f"  {str(model):<40} {format_tokens(toks):>8}  {format_cost(cost or 0):>10}")
        print()

    # By module (top 10)
    rows = conn.execute("""
        SELECT module, COUNT(*), SUM(total_tokens), SUM(cost_usd)
        FROM tokens GROUP BY module ORDER BY SUM(cost_usd) DESC LIMIT 10
    """).fetchall()
    if rows and not all(r[0] == 'proxy' for r in rows):
        print("💾 By Module (top 10)")
        print("-" * 65)
        for module, calls, toks, cost in rows:
            print(f"  {str(module):<40} {format_tokens(toks):>8}  {format_cost(cost or 0):>10}")
        print()

    conn.close()


def cmd_list(args):
    tracker = TokenTracker()
    records = tracker.get_records(
        module=args.module,
        agent_id=args.agent,
        task_id=args.task,
        limit=args.limit,
    )

    if not records:
        print("No records found")
        return

    print(f"\n📋 Last {len(records)} calls")
    print("=" * 140)
    print(
        f"{'Timestamp':<20} {'Model':<20} {'In':>8} {'Out':>8} {'Total':>8} {'Cost':>10} {'Module':<35}"
    )
    print("-" * 140)

    for r in records:
        print(
            f"{r['timestamp'][:19]:<20} {r['model']:<20} "
            f"{r['input_tokens']:>8} {r['output_tokens']:>8} {r['total_tokens']:>8} "
            f"{format_cost(r['cost_usd']):>10} {r['module']:<35}"
        )
    print()


def cmd_export(args):
    tracker = TokenTracker()
    tracker.export_csv(args.output)
    print(f"✅ Exported to {args.output}")


def cmd_audit(args):
    tracker = TokenTracker()
    records = tracker.get_records(module=args.module, limit=1000)

    if not records:
        print(f"No calls found for module: {args.module}")
        return

    module_records = [r for r in records if args.module in r["module"]]
    total_tokens = sum(r["total_tokens"] for r in module_records)
    total_cost = sum(r["cost_usd"] for r in module_records)

    print(f"\n🔍 Audit: {args.module}")
    print("=" * 80)
    print(f"Calls:        {len(module_records):,}")
    print(f"Tokens:       {format_tokens(total_tokens)}")
    print(f"Cost:         {format_cost(total_cost)}")
    print(f"Avg per call: {total_tokens // len(module_records) if module_records else 0:,} tokens")
    print()

    # By task
    by_task = {}
    for r in module_records:
        task = r["task_id"]
        if task not in by_task:
            by_task[task] = {"calls": 0, "tokens": 0, "cost": 0}
        by_task[task]["calls"] += 1
        by_task[task]["tokens"] += r["total_tokens"]
        by_task[task]["cost"] += r["cost_usd"]

    print("By Task:")
    for task, data in sorted(
        by_task.items(), key=lambda x: x[1]["cost"], reverse=True
    )[:10]:
        print(
            f"  {task:40} {data['calls']:>4} calls  {format_tokens(data['tokens']):>8}  {format_cost(data['cost']):>10}"
        )
    print()


def cmd_clear(args):
    import os

    db_path = Path.home() / ".claude" / "token_tracker" / "tokens.db"
    if db_path.exists():
        os.remove(db_path)
        print("✅ Cleared token database")
    else:
        print("Database not found")


def cmd_test(args):
    tracker = TokenTracker()
    print("\n🧪 Testing token tracker...")

    tracker.log(
        model="claude-opus-4-7",
        input_tokens=1000,
        output_tokens=2000,
        operation="messages",
        metadata={"source": "test"}
    )

    tracker.log(
        model="claude-sonnet-4-6",
        input_tokens=500,
        output_tokens=1500,
        operation="messages",
        metadata={"source": "test"}
    )

    print("✅ Test data logged\n")
    cmd_summary(args)


def cmd_watch(args):
    from .watch import watch
    budget = getattr(args, "budget", 5.0)
    watch(budget_usd=float(budget))


def cmd_burn(args):
    """Show burn rate and cost projections"""
    import sqlite3
    from pathlib import Path
    from datetime import datetime, timezone, timedelta

    db = Path.home() / ".claude" / "token_tracker" / "tokens.db"
    if not db.exists():
        print("No data yet.")
        return

    conn = sqlite3.connect(db)
    now = datetime.now(timezone.utc)

    def cost_since(minutes):
        since = (now - timedelta(minutes=minutes)).isoformat()
        row = conn.execute(
            "SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
            (since,)
        ).fetchone()
        return row[0] or 0, row[1] or 0, row[2] or 0

    c1, t1, cost1 = cost_since(1)
    c5, t5, cost5 = cost_since(5)
    c60, t60, cost60 = cost_since(60)
    today = now.date().isoformat()
    today_row = conn.execute(
        "SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?",
        (today + "T00:00:00Z",)
    ).fetchone()
    today_cost = today_row[2] or 0

    conn.close()

    tpm5 = (t5 or 0) / 5
    cpm5 = (cost5 or 0) / 5
    proj_hour  = cpm5 * 60
    proj_day   = cpm5 * 60 * 24
    proj_month = cpm5 * 60 * 24 * 30

    print("\n🔥 Burn Rate & Projections")
    print("=" * 50)
    print(f"Last  1 min:   {format_tokens(t1):>8}   {format_cost(cost1)}")
    print(f"Last  5 min:   {format_tokens(t5):>8}   {format_cost(cost5)}  ({tpm5:,.0f} tok/min avg)")
    print(f"Last 60 min:   {format_tokens(t60):>8}   {format_cost(cost60)}")
    print(f"Today so far:  {format_tokens(today_row[1]):>8}   {format_cost(today_cost)}")
    print()
    print("Projections (at current 5-min rate):")
    print(f"  Per hour:    {format_cost(proj_hour)}")
    print(f"  Per day:     {format_cost(proj_day)}")
    print(f"  Per month:   {format_cost(proj_month)}")
    print()


def cmd_alert(args):
    """Configure cost alerts"""
    from .alerts import load_config, save_config

    cfg = load_config()

    if args.daily:
        cfg["daily_budget_usd"] = float(args.daily)
        print(f"✅ Daily budget set: ${float(args.daily):.2f}")

    if args.spike:
        cfg["spike_threshold_tokens"] = int(args.spike)
        print(f"✅ Spike threshold set: {int(args.spike):,} tokens")

    if args.disable:
        cfg["enabled"] = False
        print("✅ Alerts disabled")

    if args.enable:
        cfg["enabled"] = True
        print("✅ Alerts enabled")

    save_config(cfg)

    print(f"\nCurrent alert config:")
    print(f"  Enabled:          {cfg['enabled']}")
    print(f"  Daily budget:     ${cfg['daily_budget_usd']:.2f}")
    print(f"  Spike threshold:  {cfg['spike_threshold_tokens']:,} tokens")
    print(f"  Desktop notify:   {cfg['notify_desktop']}")


def main():
    parser = argparse.ArgumentParser(
        description="Token usage tracker for Claude API",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  tokens summary           # Show usage overview
  tokens list             # Show recent calls
  tokens list -m anthropic # Filter by module
  tokens audit core       # Deep dive on module
  tokens export out.csv   # Export all data
""",
    )

    subparsers = parser.add_subparsers(dest="cmd", help="Command")

    # Summary
    subparsers.add_parser("summary", help="Show usage overview")

    # List
    list_parser = subparsers.add_parser("list", help="Show recent calls")
    list_parser.add_argument(
        "-m", "--module", help="Filter by module name", default=None
    )
    list_parser.add_argument("-a", "--agent", help="Filter by agent", default=None)
    list_parser.add_argument("-t", "--task", help="Filter by task", default=None)
    list_parser.add_argument("-n", "--limit", type=int, default=100, help="Limit results")

    # Export
    export_parser = subparsers.add_parser("export", help="Export to CSV")
    export_parser.add_argument("output", help="Output file path")

    # Audit
    audit_parser = subparsers.add_parser("audit", help="Deep dive on module")
    audit_parser.add_argument("module", help="Module name to audit")

    # Clear
    subparsers.add_parser("clear", help="Clear all data")

    # Test
    subparsers.add_parser("test", help="Log test data to verify system works")

    # Watch
    watch_parser = subparsers.add_parser("watch", help="Live dashboard (refreshes every 2s)")
    watch_parser.add_argument("--budget", type=float, default=5.0, help="Daily budget USD (default: 5.0)")

    # Burn
    subparsers.add_parser("burn", help="Show burn rate and cost projections")

    # Alert config
    alert_parser = subparsers.add_parser("alert", help="Configure cost alerts")
    alert_parser.add_argument("--daily", metavar="USD", help="Set daily budget (e.g. --daily 10)")
    alert_parser.add_argument("--spike", metavar="TOKENS", help="Set spike threshold tokens")
    alert_parser.add_argument("--enable", action="store_true", help="Enable alerts")
    alert_parser.add_argument("--disable", action="store_true", help="Disable alerts")

    args = parser.parse_args()

    if not args.cmd:
        parser.print_help()
        return

    # Suppress urllib3 noise
    import warnings
    warnings.filterwarnings("ignore")

    try:
        if args.cmd == "summary":
            cmd_summary(args)
        elif args.cmd == "list":
            cmd_list(args)
        elif args.cmd == "export":
            cmd_export(args)
        elif args.cmd == "audit":
            cmd_audit(args)
        elif args.cmd == "clear":
            cmd_clear(args)
        elif args.cmd == "test":
            cmd_test(args)
        elif args.cmd == "watch":
            cmd_watch(args)
        elif args.cmd == "burn":
            cmd_burn(args)
        elif args.cmd == "alert":
            cmd_alert(args)
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
