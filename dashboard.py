#!/usr/bin/env python3
"""
Token Tracker Web Dashboard — Flask app on localhost:9877
Real-time updates via SSE. No external JS dependencies.
"""

import json
import sqlite3
import time
import warnings
warnings.filterwarnings("ignore")

from datetime import datetime, timezone, timedelta
from pathlib import Path
from flask import Flask, Response, jsonify, render_template_string

DB_PATH = Path.home() / ".claude" / "token_tracker" / "tokens.db"

app = Flask(__name__)


def db():
    if not DB_PATH.exists():
        return None
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def fmt_tok(n):
    if not n: return "0"
    n = int(n)
    if n >= 1_000_000: return f"{n/1_000_000:.1f}M"
    if n >= 1_000:     return f"{n/1_000:.1f}K"
    return str(n)


def get_dashboard_data():
    conn = db()
    if not conn:
        return {}

    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    hour_ago  = (now - timedelta(hours=1)).isoformat()
    week_ago  = (now - timedelta(days=7)).isoformat()
    month_ago = (now - timedelta(days=30)).isoformat()

    def q(sql, *args):
        return conn.execute(sql, args).fetchone()

    def qa(sql, *args):
        return conn.execute(sql, args).fetchall()

    # Totals
    total    = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd), SUM(cache_savings_usd) FROM tokens")
    today_r  = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd), SUM(cache_savings_usd) FROM tokens WHERE timestamp >= ?", today+"T00:00:00Z")
    hour_r   = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?", hour_ago)
    week_r   = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?", week_ago)

    # Daily trend — last 30 days (SUBSTR handles ISO 8601 T-separator timestamps)
    daily = qa("""
        SELECT SUBSTR(timestamp, 1, 10) as day,
               COUNT(*) as calls,
               SUM(total_tokens) as tokens,
               SUM(cost_usd) as cost,
               SUM(cache_savings_usd) as saved
        FROM tokens WHERE timestamp >= ?
        GROUP BY SUBSTR(timestamp, 1, 10)
        ORDER BY day
    """, month_ago)

    # Burn rate: 24h rolling average (more stable than 1h)
    day_ago = (now - timedelta(hours=24)).isoformat()
    day24_r = q("SELECT COUNT(*), SUM(total_tokens), SUM(cost_usd) FROM tokens WHERE timestamp >= ?", day_ago)

    # By agent (all-time for broader picture)
    by_agent = qa("""
        SELECT source_agent, COUNT(*) as calls, SUM(total_tokens) as tokens,
               SUM(cost_usd) as cost, SUM(cache_savings_usd) as saved
        FROM tokens
        GROUP BY source_agent ORDER BY cost DESC
    """)

    # By provider (all-time)
    by_prov = qa("""
        SELECT source_type, COUNT(*) as calls, SUM(total_tokens) as tokens, SUM(cost_usd) as cost
        FROM tokens
        GROUP BY source_type ORDER BY cost DESC
    """)

    # Efficiency: cost per 1K output tokens per model (all-time)
    efficiency = qa("""
        SELECT model,
               COUNT(*) as calls,
               SUM(input_tokens) as total_in,
               SUM(output_tokens) as total_out,
               SUM(cost_usd) as cost,
               SUM(cache_read_tokens) as cache_r,
               SUM(cache_savings_usd) as saved,
               ROUND(SUM(cost_usd) / MAX(SUM(output_tokens)/1000.0, 0.001), 4) as cost_per_1k_out
        FROM tokens
        GROUP BY model HAVING SUM(output_tokens) > 100
        ORDER BY cost_per_1k_out
    """)

    # Recent calls
    recent = qa("""
        SELECT timestamp, model, input_tokens, output_tokens, cost_usd,
               source_agent, source_type, cache_read_tokens, cache_savings_usd, project
        FROM tokens ORDER BY timestamp DESC LIMIT 50
    """)

    # Cache stats (all-time)
    cache_stats = q("""
        SELECT SUM(cache_read_tokens), SUM(cache_write_tokens), SUM(cache_savings_usd)
        FROM tokens
    """)

    # By project (all-time)
    by_project = qa("""
        SELECT project, COUNT(*) as calls, SUM(total_tokens) as tokens, SUM(cost_usd) as cost
        FROM tokens WHERE project != ''
        GROUP BY project ORDER BY cost DESC LIMIT 10
    """)

    conn.close()

    def row(r): return dict(r) if r else {}
    def rows(rs): return [dict(r) for r in rs]

    return {
        "total": row(total),
        "today": row(today_r),
        "hour": row(hour_r),
        "day24": row(day24_r),
        "week": row(week_r),
        "daily": rows(daily),
        "by_agent": rows(by_agent),
        "by_provider": rows(by_prov),
        "efficiency": rows(efficiency),
        "recent": rows(recent),
        "cache": row(cache_stats),
        "by_project": rows(by_project),
        "ts": datetime.now(timezone.utc).isoformat(),
    }


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Token Tracker</title>
<style>
  :root {
    --bg: #0f1117; --card: #1a1d27; --border: #2a2d3e;
    --text: #e2e8f0; --dim: #64748b; --accent: #7c3aed;
    --green: #10b981; --red: #ef4444; --yellow: #f59e0b;
    --blue: #3b82f6; --cyan: #06b6d4;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font-family: 'SF Mono', 'Fira Code', monospace; font-size: 13px; }
  header { background: var(--card); border-bottom: 1px solid var(--border); padding: 16px 24px; display: flex; align-items: center; justify-content: space-between; position: sticky; top: 0; z-index: 10; }
  header h1 { font-size: 16px; font-weight: 700; color: var(--accent); letter-spacing: 1px; }
  .live-dot { width: 8px; height: 8px; background: var(--green); border-radius: 50%; display: inline-block; margin-right: 8px; animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }
  .grid { display: grid; grid-template-columns: repeat(6, 1fr); gap: 16px; padding: 24px; }
  .grid2 { display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px; padding: 0 24px 24px; }
  @media (max-width: 1100px) { .grid { grid-template-columns: repeat(3, 1fr); } }
  @media (max-width: 700px)  { .grid { grid-template-columns: repeat(2, 1fr); } .grid2 { grid-template-columns: 1fr; } }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 20px; }
  .card h2 { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: var(--dim); margin-bottom: 8px; }
  .stat { font-size: 28px; font-weight: 700; color: var(--text); }
  .stat-sub { font-size: 12px; color: var(--dim); margin-top: 4px; }
  .green { color: var(--green); }
  .red { color: var(--red); }
  .yellow { color: var(--yellow); }
  .budget-bar { height: 6px; background: var(--border); border-radius: 3px; margin-top: 10px; overflow: hidden; }
  .budget-fill { height: 100%; border-radius: 3px; transition: width 1s; }
  table { width: 100%; border-collapse: collapse; }
  th { color: var(--dim); font-size: 11px; text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border); text-transform: uppercase; letter-spacing: 0.5px; }
  td { padding: 7px 8px; border-bottom: 1px solid var(--border); font-size: 12px; }
  tr:last-child td { border-bottom: none; }
  tr:hover td { background: rgba(124,58,237,0.05); }
  .bar-cell { display: flex; align-items: center; gap: 8px; }
  .mini-bar { height: 6px; border-radius: 3px; background: var(--accent); min-width: 2px; }
  .chart-wrap { margin-top: 8px; position: relative; }
  .chart-header { display: flex; justify-content: space-between; font-size: 10px; color: var(--dim); margin-bottom: 6px; }
  .chart-bars { display: flex; align-items: flex-end; gap: 2px; height: 100px; padding-bottom: 20px; position: relative; }
  .chart-axis { position: absolute; bottom: 20px; left: 0; right: 0; height: 1px; background: var(--border); }
  .bar-col { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: flex-end; cursor: pointer; position: relative; height: 100%; padding-bottom: 0; }
  .bar-col .b { width: 100%; border-radius: 2px 2px 0 0; background: var(--accent); min-height: 2px; transition: height 0.5s, background 0.2s; position: absolute; bottom: 0; }
  .bar-col:hover .b { background: var(--cyan); }
  .bar-col .l { position: absolute; bottom: -18px; font-size: 8px; color: var(--dim); white-space: nowrap; }
  .bar-col .tip { display: none; position: absolute; bottom: calc(100% + 4px); background: #000; border: 1px solid var(--border); border-radius: 4px; padding: 4px 8px; font-size: 10px; white-space: nowrap; z-index: 20; pointer-events: none; }
  .bar-col:hover .tip { display: block; }
  .feed { font-size: 11px; max-height: 340px; overflow-y: auto; }
  .feed-row { display: grid; grid-template-columns: 80px 160px 60px 60px 70px minmax(0, 220px) 1fr; gap: 6px; padding: 5px 8px; border-bottom: 1px solid var(--border); align-items: center; overflow: hidden; }
  .feed-row:hover { background: rgba(124,58,237,0.05); }
  .tag { display: inline-block; padding: 1px 6px; border-radius: 3px; font-size: 10px; }
  .tag-a { background: rgba(16,185,129,0.15); color: var(--green); }
  .tag-o { background: rgba(59,130,246,0.15); color: var(--blue); }
  .tag-x { background: rgba(245,158,11,0.15); color: var(--yellow); }
  .tag-b { background: rgba(239,68,68,0.15); color: var(--red); }
  .cache-badge { color: var(--cyan); font-size: 10px; }
  #last-updated { font-size: 11px; color: var(--dim); }
  .section-title { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: var(--dim); padding: 16px 24px 8px; }
</style>
</head>
<body>
<header>
  <h1>🔥 TOKEN TRACKER</h1>
  <div>
    <span class="live-dot"></span>
    <span style="color:var(--green);font-size:11px">LIVE</span>
    &nbsp;&nbsp;
    <span id="last-updated" style="color:var(--dim)">connecting...</span>
  </div>
</header>

<!-- KPI Cards -->
<div class="grid" id="kpi-grid">
  <div class="card"><h2>All-Time Cost</h2><div class="stat" id="total-cost">—</div><div class="stat-sub" id="total-calls">— calls</div></div>
  <div class="card"><h2>Today's Cost</h2><div class="stat green" id="today-cost">—</div>
    <div class="stat-sub" id="today-calls">— calls</div>
    <div class="budget-bar"><div class="budget-fill" id="budget-fill" style="width:0%;background:var(--green)"></div></div>
    <div class="stat-sub" id="budget-pct" style="margin-top:4px">of $5/day budget</div>
  </div>
  <div class="card"><h2>Last Hour</h2><div class="stat" id="hour-cost">—</div><div class="stat-sub" id="hour-tokens">—</div></div>
  <div class="card"><h2>Cache Savings Today</h2><div class="stat cyan" id="cache-saved">—</div><div class="stat-sub" id="cache-reads">— cache reads</div></div>
  <div class="card"><h2>Burn Rate</h2><div class="stat yellow" id="burn-rate">—</div><div class="stat-sub" id="burn-proj">/month projected</div></div>
  <div class="card"><h2>This Week</h2><div class="stat" id="week-cost">—</div><div class="stat-sub" id="week-tokens">—</div></div>
</div>

<!-- Daily Trend Chart -->
<div class="section-title">30-DAY SPEND TREND</div>
<div style="padding: 0 24px 16px">
  <div class="card">
    <div class="chart-wrap">
      <div class="chart-bars" id="daily-chart"></div>
    </div>
  </div>
</div>

<div class="grid2">
  <!-- By Agent -->
  <div class="card">
    <h2>By Agent (all-time)</h2>
    <table><thead><tr><th>Agent</th><th>Tokens</th><th>Cost</th><th>Saved</th><th>Share</th></tr></thead>
    <tbody id="agent-table"></tbody></table>
  </div>

  <!-- By Provider -->
  <div class="card">
    <h2>By Provider (all-time)</h2>
    <table><thead><tr><th>Provider</th><th>Calls</th><th>Tokens</th><th>Cost</th></tr></thead>
    <tbody id="provider-table"></tbody></table>
  </div>

  <!-- Model Efficiency -->
  <div class="card">
    <h2>Model Efficiency (7 days)</h2>
    <table><thead><tr><th>Model</th><th>$/1K out</th><th>Calls</th><th>Cost</th><th>Cache Saved</th></tr></thead>
    <tbody id="efficiency-table"></tbody></table>
  </div>

  <!-- By Project -->
  <div class="card">
    <h2>By Project (7 days)</h2>
    <table><thead><tr><th>Project</th><th>Calls</th><th>Tokens</th><th>Cost</th></tr></thead>
    <tbody id="project-table"></tbody></table>
  </div>
</div>

<!-- Live Feed -->
<div class="section-title">LIVE CALL FEED</div>
<div style="padding: 0 24px 32px">
  <div class="card">
    <div class="feed">
      <div class="feed-row" style="font-size:10px;color:var(--dim);font-weight:bold">
        <span>TIME</span><span>MODEL</span><span>INPUT</span><span>OUTPUT</span><span>COST</span><span>SOURCE</span>
      </div>
      <div id="feed-body"></div>
    </div>
  </div>
</div>

<script>
const BUDGET = 5.0;

function fmt(n, decimals=4) {
  return '$' + parseFloat(n||0).toFixed(decimals);
}
function fmtTok(n) {
  if (!n) return '0';
  n = parseInt(n);
  if (n >= 1e6) return (n/1e6).toFixed(1) + 'M';
  if (n >= 1e3) return (n/1e3).toFixed(1) + 'K';
  return n.toString();
}
function provTag(p) {
  const tags = {anthropic:'a', openrouter:'o', xynaa:'x', bedrock:'b', openai:'o'};
  const cls  = {a:'tag-a', o:'tag-o', x:'tag-x', b:'tag-b'};
  const t    = tags[p] || 'o';
  return `<span class="tag ${cls[t]||'tag-o'}">${p||'?'}</span>`;
}

function update(d) {
  // KPIs
  document.getElementById('total-cost').textContent   = fmt(d.total['SUM(cost_usd)'], 2);
  document.getElementById('total-calls').textContent  = (d.total['COUNT(*)']||0).toLocaleString() + ' calls';
  document.getElementById('today-cost').textContent   = fmt(d.today['SUM(cost_usd)'], 2);
  document.getElementById('today-calls').textContent  = (d.today['COUNT(*)']||0) + ' calls';
  document.getElementById('hour-cost').textContent    = fmt(d.hour['SUM(cost_usd)'], 4);
  document.getElementById('hour-tokens').textContent  = fmtTok(d.hour['SUM(total_tokens)']) + ' tokens';
  document.getElementById('week-cost').textContent    = fmt(d.week['SUM(cost_usd)'], 2);
  document.getElementById('week-tokens').textContent  = fmtTok(d.week['SUM(total_tokens)']) + ' tokens';

  // Cache
  const saved = parseFloat(d.cache['SUM(cache_savings_usd)']||0);
  const cacheR = parseInt(d.cache['SUM(cache_read_tokens)']||0);
  document.getElementById('cache-saved').textContent = fmt(saved, 4);
  document.getElementById('cache-reads').textContent = fmtTok(cacheR) + ' tokens served from cache';

  // Budget
  const todayCost = parseFloat(d.today['SUM(cost_usd)']||0);
  const pct = Math.min(todayCost / BUDGET * 100, 100);
  const fill = document.getElementById('budget-fill');
  fill.style.width = pct + '%';
  fill.style.background = pct >= 100 ? 'var(--red)' : pct >= 80 ? 'var(--yellow)' : 'var(--green)';
  document.getElementById('budget-pct').textContent = pct.toFixed(1) + '% of $' + BUDGET + '/day';

  // Burn rate — 24h rolling average (more stable than 1h)
  const day24Cost = parseFloat((d.day24||{})['SUM(cost_usd)']||0);
  const cpm = day24Cost / (24 * 60);
  const monthly = cpm * 60 * 24 * 30;
  document.getElementById('burn-rate').textContent = fmt(cpm, 4) + '/min';
  document.getElementById('burn-proj').textContent = fmt(monthly, 2) + '/month (24h avg)';

  // Daily chart
  const chart = document.getElementById('daily-chart');
  chart.innerHTML = '';
  if (d.daily && d.daily.length) {
    const maxCost = Math.max(...d.daily.map(r => parseFloat(r.cost||0)), 0.0001);
    d.daily.forEach((r, i) => {
      const h = Math.max((parseFloat(r.cost||0) / maxCost) * 80, 2);
      // Show label every 5th bar to avoid clutter
      const label = (i % 5 === 0 && r.day) ? r.day.slice(5) : '';
      chart.innerHTML += `<div class="bar-col" title="${r.day}: ${fmt(r.cost,4)} (${(r.calls||0)} calls)">
        <div class="b" style="height:${h}px"></div>
        <div class="l">${label}</div>
      </div>`;
    });
  } else {
    chart.innerHTML = '<div style="color:var(--dim);padding:20px">No data yet</div>';
  }

  // By Agent
  const agentTbl = document.getElementById('agent-table');
  const maxAgentCost = Math.max(...(d.by_agent||[]).map(r => parseFloat(r.cost||0)), 0.001);
  agentTbl.innerHTML = (d.by_agent||[]).map(r => {
    const w = Math.round(parseFloat(r.cost||0) / maxAgentCost * 60);
    const saved = parseFloat(r.saved||0);
    return `<tr>
      <td>${r.source_agent||'?'}</td>
      <td>${fmtTok(r.tokens)}</td>
      <td><b>${fmt(r.cost, 4)}</b></td>
      <td class="green">${saved > 0 ? fmt(saved,4) : '—'}</td>
      <td><div class="bar-cell"><div class="mini-bar" style="width:${w}px"></div></div></td>
    </tr>`;
  }).join('');

  // By Provider
  const provTbl = document.getElementById('provider-table');
  provTbl.innerHTML = (d.by_provider||[]).map(r => `<tr>
    <td>${provTag(r.source_type)}</td>
    <td>${r.calls||0}</td>
    <td>${fmtTok(r.tokens)}</td>
    <td><b>${fmt(r.cost, 4)}</b></td>
  </tr>`).join('');

  // Efficiency
  const effTbl = document.getElementById('efficiency-table');
  effTbl.innerHTML = (d.efficiency||[]).slice(0,10).map((r,i) => `<tr>
    <td>${r.model ? r.model.slice(0,30) : '?'}</td>
    <td class="${i===0?'green':''}">${fmt(r.cost_per_1k_out, 4)}</td>
    <td>${r.calls||0}</td>
    <td>${fmt(r.cost, 4)}</td>
    <td class="green">${parseFloat(r.saved||0)>0 ? fmt(r.saved,4) : '—'}</td>
  </tr>`).join('');

  // By Project
  const projTbl = document.getElementById('project-table');
  projTbl.innerHTML = (d.by_project||[]).length ? (d.by_project||[]).map(r => `<tr>
    <td>${r.project||'?'}</td>
    <td>${r.calls||0}</td>
    <td>${fmtTok(r.tokens)}</td>
    <td>${fmt(r.cost, 4)}</td>
  </tr>`).join('') : '<tr><td colspan="4" style="color:var(--dim);text-align:center">No project data (set X-Project header)</td></tr>';

  // Feed
  const feed = document.getElementById('feed-body');
  feed.innerHTML = (d.recent||[]).map(r => {
    const t = r.timestamp ? r.timestamp.slice(11,19) : '?';
    const m = (r.model||'?').slice(0,20);
    const cache = parseInt(r.cache_read_tokens||0);
    const saved = parseFloat(r.cache_savings_usd||0);
    const cacheStr = cache ? `<span class="cache-badge"> ⚡${fmtTok(cache)} cached</span>` : '';
    return `<div class="feed-row">
      <span style="color:var(--dim)">${t}</span>
      <span title="${r.model}">${m}${cacheStr}</span>
      <span>${fmtTok(r.input_tokens)}</span>
      <span>${fmtTok(r.output_tokens)}</span>
      <span><b>${fmt(r.cost_usd, 4)}</b></span>
      <span>${provTag(r.source_type)} ${r.source_agent||'?'}</span>
    </div>`;
  }).join('');

  document.getElementById('last-updated').textContent = 'updated ' + new Date().toLocaleTimeString();
}

// SSE for real-time updates
const es = new EventSource('/stream');
es.onmessage = (e) => {
  try { update(JSON.parse(e.data)); } catch(err) { console.error(err); }
};
es.onerror = () => {
  document.getElementById('last-updated').textContent = 'reconnecting...';
};

// Also fetch immediately on load
fetch('/data').then(r=>r.json()).then(update).catch(console.error);
</script>
</body>
</html>"""


@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/data")
def data():
    return jsonify(get_dashboard_data())


@app.route("/stream")
def stream():
    """SSE endpoint — pushes updates every 3 seconds"""
    def generate():
        while True:
            try:
                d = get_dashboard_data()
                yield f"data: {json.dumps(d)}\n\n"
            except Exception as e:
                yield f"data: {{}}\n\n"
            time.sleep(3)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def start_dashboard(host="localhost", port=9877):
    import logging as _log
    _log.getLogger("werkzeug").setLevel(_log.ERROR)
    print(f"Token Tracker Dashboard → http://{host}:{port}")
    app.run(host=host, port=port, debug=False, threaded=True)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=9877)
    args = p.parse_args()
    start_dashboard(args.host, args.port)
