"""Agent management CLI for registering and configuring agents"""

import argparse
import json
import sys
from pathlib import Path
from .collector import TokenCollector


CONFIG_DIR = Path.home() / ".claude" / "token_tracker"


def cmd_register(args):
    """Register new agent"""
    collector = TokenCollector()

    try:
        result = collector.register_agent(args.name)
        print(f"\n✅ Agent registered: {args.name}")
        print(f"\nSave these credentials securely:")
        print(f"  Agent ID:  {result['agent_id']}")
        print(f"  API Token: {result['api_token']}")
        print(f"\nAdd to agent config (~/.claude/token_tracker/agent_config.json):")
        print(f"""
{{
  "collector_url": "http://localhost:8765",
  "agent_id": "{result['agent_id']}",
  "api_token": "{result['api_token']}"
}}
""")
    except ValueError as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


def cmd_list(args):
    """List all agents"""
    collector = TokenCollector()
    agents = collector.get_all_agents()

    if not agents:
        print("No agents registered")
        return

    print("\n📋 Registered Agents")
    print("=" * 80)
    print(
        f"{'Name':<30} {'Status':<10} {'Created':<20} {'Last Seen':<20}"
    )
    print("-" * 80)

    for agent in agents:
        status = "✅ Enabled" if agent["enabled"] else "❌ Disabled"
        print(
            f"{agent['name']:<30} {status:<10} {agent['created_at'][:19]:<20} {agent['last_seen'][:19]:<20}"
        )
    print()


def cmd_summary(args):
    """Show token usage by agent"""
    collector = TokenCollector()
    summary = collector.get_agent_summary()

    total = summary["total"]
    print("\n📊 Token Usage by Agent")
    print("=" * 70)
    print(f"Total Calls:    {total['calls']:,}")
    print(f"Total Tokens:   {total['tokens']:,}")
    print(f"Total Cost:     ${total['cost_usd']:.4f}")
    print()

    if summary["by_agent"]:
        print("Agent Breakdown:")
        print("-" * 70)
        print(f"{'Agent':<30} {'Calls':>10} {'Tokens':>12} {'Cost':>10}")
        print("-" * 70)
        for item in summary["by_agent"]:
            tokens_fmt = (
                f"{item['tokens'] / 1_000_000:.1f}M"
                if item["tokens"] >= 1_000_000
                else f"{item['tokens'] / 1_000:.1f}K"
                if item["tokens"] >= 1_000
                else str(item["tokens"])
            )
            print(
                f"{item['agent']:<30} {item['calls']:>10,} {tokens_fmt:>12} ${item['cost']:>9.4f}"
            )
    print()


def cmd_enable(args):
    """Enable an agent"""
    collector = TokenCollector()
    import sqlite3

    conn = sqlite3.connect(collector._init_dbs.__globals__["AGENTS_DB_PATH"])
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE agents SET enabled = 1 WHERE name = ?",
        (args.name,),
    )
    if cursor.rowcount == 0:
        print(f"❌ Agent not found: {args.name}")
        conn.close()
        sys.exit(1)
    conn.commit()
    conn.close()
    print(f"✅ Enabled: {args.name}")


def cmd_disable(args):
    """Disable an agent"""
    collector = TokenCollector()
    import sqlite3

    conn = sqlite3.connect(collector._init_dbs.__globals__["AGENTS_DB_PATH"])
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE agents SET enabled = 0 WHERE name = ?",
        (args.name,),
    )
    if cursor.rowcount == 0:
        print(f"❌ Agent not found: {args.name}")
        conn.close()
        sys.exit(1)
    conn.commit()
    conn.close()
    print(f"✅ Disabled: {args.name}")


def main():
    parser = argparse.ArgumentParser(
        description="Manage token tracking agents",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  tokens-agent register vscode
  tokens-agent register antigravity
  tokens-agent list
  tokens-agent summary
  tokens-agent enable vscode
""",
    )

    subparsers = parser.add_subparsers(dest="cmd", help="Command")

    # Register
    register_parser = subparsers.add_parser("register", help="Register new agent")
    register_parser.add_argument("name", help="Agent name (vscode, antigravity, etc)")

    # List
    subparsers.add_parser("list", help="List registered agents")

    # Summary
    subparsers.add_parser("summary", help="Show usage by agent")

    # Enable
    enable_parser = subparsers.add_parser("enable", help="Enable agent")
    enable_parser.add_argument("name", help="Agent name")

    # Disable
    disable_parser = subparsers.add_parser("disable", help="Disable agent")
    disable_parser.add_argument("name", help="Agent name")

    args = parser.parse_args()

    if not args.cmd:
        parser.print_help()
        return

    try:
        if args.cmd == "register":
            cmd_register(args)
        elif args.cmd == "list":
            cmd_list(args)
        elif args.cmd == "summary":
            cmd_summary(args)
        elif args.cmd == "enable":
            cmd_enable(args)
        elif args.cmd == "disable":
            cmd_disable(args)
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
