#!/usr/bin/env python3
"""
Universal AI API proxy — token tracking for all providers.
Anthropic native + OpenAI-compatible (OpenRouter, Xynaa, Bedrock, OpenAI, Ollama).
Tracks: tokens, cost, cache hits, project/git context, source agent, provider.
"""

import json
import os
import sqlite3
import uuid
import threading
import hashlib
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [PROXY] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

DB_PATH = Path.home() / ".claude" / "token_tracker" / "tokens.db"

# ─── Pricing (USD per million tokens) ──────────────────────────────────────────
PRICING = {
    # Anthropic
    "claude-opus-4-7":             {"input": 15.0,  "output": 75.0,  "cache_read": 1.50,  "cache_write": 18.75},
    "claude-opus-4-6":             {"input": 15.0,  "output": 75.0,  "cache_read": 1.50,  "cache_write": 18.75},
    "claude-sonnet-4-6":           {"input": 3.0,   "output": 15.0,  "cache_read": 0.30,  "cache_write": 3.75},
    "claude-haiku-4-5":            {"input": 0.80,  "output": 4.0,   "cache_read": 0.08,  "cache_write": 1.0},
    "claude-haiku-4-5-20251001":   {"input": 0.80,  "output": 4.0,   "cache_read": 0.08,  "cache_write": 1.0},
    "claude-3-5-sonnet-20241022":  {"input": 3.0,   "output": 15.0,  "cache_read": 0.30,  "cache_write": 3.75},
    "claude-3-opus-20240229":      {"input": 15.0,  "output": 75.0,  "cache_read": 1.50,  "cache_write": 18.75},
    # OpenAI
    "gpt-5":                       {"input": 5.0,   "output": 20.0,  "cache_read": 2.50,  "cache_write": 0},
    "gpt-5.4":                     {"input": 5.0,   "output": 20.0,  "cache_read": 2.50,  "cache_write": 0},
    "gpt-4o":                      {"input": 2.5,   "output": 10.0,  "cache_read": 1.25,  "cache_write": 0},
    "gpt-4o-mini":                 {"input": 0.15,  "output": 0.60,  "cache_read": 0.075, "cache_write": 0},
    "o1":                          {"input": 15.0,  "output": 60.0,  "cache_read": 7.50,  "cache_write": 0},
    "o3":                          {"input": 10.0,  "output": 40.0,  "cache_read": 2.50,  "cache_write": 0},
    "o3-mini":                     {"input": 1.10,  "output": 4.40,  "cache_read": 0.55,  "cache_write": 0},
    # OpenRouter / DeepSeek
    "deepseek/deepseek-r1":        {"input": 0.55,  "output": 2.19,  "cache_read": 0.14,  "cache_write": 0},
    "deepseek/deepseek-v3":        {"input": 0.14,  "output": 0.28,  "cache_read": 0.07,  "cache_write": 0},
    "openai/gpt-4o":               {"input": 2.5,   "output": 10.0,  "cache_read": 1.25,  "cache_write": 0},
    "openai/gpt-4o-mini":          {"input": 0.15,  "output": 0.60,  "cache_read": 0.075, "cache_write": 0},
    "anthropic/claude-opus-4-7":   {"input": 15.0,  "output": 75.0,  "cache_read": 1.50,  "cache_write": 18.75},
    "anthropic/claude-sonnet-4-6": {"input": 3.0,   "output": 15.0,  "cache_read": 0.30,  "cache_write": 3.75},
    "meta-llama/llama-3.3-70b-instruct": {"input": 0.12, "output": 0.30, "cache_read": 0, "cache_write": 0},
}

UPSTREAMS = {
    "anthropic":  "https://api.anthropic.com",
    "openrouter": "https://openrouter.ai",
    "xynaa":      "https://api.xynaa.com",
    "openai":     "https://api.openai.com",
    "bedrock":    "https://bedrock-mantle.us-east-1.api.aws",
    "ollama":     "http://127.0.0.1:11434",
}

_db_lock = threading.Lock()
_recent_hashes: dict[str, float] = {}   # dedup: request_hash → timestamp
_recent_hashes_lock = threading.Lock()


def _ensure_schema(conn: sqlite3.Connection):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tokens (
            id TEXT PRIMARY KEY, timestamp TEXT, model TEXT,
            input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0, cost_usd REAL DEFAULT 0,
            module TEXT DEFAULT '', task_id TEXT DEFAULT '',
            agent_id TEXT DEFAULT '', operation TEXT DEFAULT '',
            metadata TEXT DEFAULT '{}', session_id TEXT DEFAULT '',
            source_agent TEXT DEFAULT '', source_type TEXT DEFAULT '',
            cache_read_tokens INTEGER DEFAULT 0, cache_write_tokens INTEGER DEFAULT 0,
            cache_savings_usd REAL DEFAULT 0, project TEXT DEFAULT '',
            request_id TEXT DEFAULT ''
        )
    """)
    for idx in [
        "CREATE INDEX IF NOT EXISTS idx_ts    ON tokens(timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_date  ON tokens(SUBSTR(timestamp, 1, 10))",
        "CREATE INDEX IF NOT EXISTS idx_agent ON tokens(source_agent)",
        "CREATE INDEX IF NOT EXISTS idx_prov  ON tokens(source_type)",
        "CREATE INDEX IF NOT EXISTS idx_proj  ON tokens(project)",
    ]:
        conn.execute(idx)


def get_pricing(model: str) -> dict:
    if model in PRICING:
        return PRICING[model]
    for k, v in PRICING.items():
        if k in model or model in k:
            return v
    return {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def detect_upstream(path: str, auth: str) -> tuple:
    """Return (base_url, provider, real_path)"""
    for name, base in UPSTREAMS.items():
        if path.startswith(f"/{name}/"):
            return base, name, path[len(f"/{name}"):]
    if "/messages" in path:
        return UPSTREAMS["anthropic"], "anthropic", path
    key = auth.replace("Bearer ", "").replace("x-api-key: ", "").strip()
    if key.startswith("sk-or-"):
        return UPSTREAMS["openrouter"], "openrouter", path
    if key.startswith("sk-ant-"):
        return UPSTREAMS["anthropic"], "anthropic", path
    return UPSTREAMS["openrouter"], "openrouter", path


def extract_source_agent(headers: dict) -> str:
    xs = headers.get("x-source-agent", "")
    if xs:
        return xs
    ua = headers.get("user-agent", "").lower()
    if "claude-code" in ua or "anthropic-sdk" in ua:
        return "claude-code"
    if "electron" in ua or "vscode" in ua or "antigravity" in ua:
        return "antigravity-vscode"
    if "hermes" in ua:
        return "hermes"
    if "openclaw" in ua:
        return "openclaw"
    if "python" in ua:
        return "python-sdk"
    if "node" in ua:
        return "node-sdk"
    return (ua[:40] or "unknown")


def extract_project(headers: dict) -> str:
    """Extract project context from headers or env"""
    proj = headers.get("x-project", "")
    if proj:
        return proj
    # Try to get from cwd header that some clients send
    cwd = headers.get("x-cwd", "") or headers.get("x-working-directory", "")
    if cwd:
        # Just use the last 2 path components
        parts = cwd.rstrip("/").split("/")
        return "/".join(parts[-2:]) if len(parts) >= 2 else cwd
    return ""


def is_duplicate(req_body: bytes, source_agent: str) -> bool:
    """
    Dedup check: same body + agent within 5 seconds = double-count.
    Happens when SDK patch hook + proxy both fire for same call.
    """
    h = hashlib.md5(req_body + source_agent.encode()).hexdigest()
    now = datetime.now(timezone.utc).timestamp()
    with _recent_hashes_lock:
        if h in _recent_hashes and now - _recent_hashes[h] < 5.0:
            return True
        _recent_hashes[h] = now
        # Prune old entries
        cutoff = now - 10.0
        dead = [k for k, t in _recent_hashes.items() if t < cutoff]
        for k in dead:
            del _recent_hashes[k]
    return False


def log_usage(
    model: str,
    input_tokens: int,
    output_tokens: int,
    source_agent: str,
    provider: str,
    operation: str = "messages",
    metadata: dict = None,
    cache_read_tokens: int = 0,
    cache_write_tokens: int = 0,
    project: str = "",
):
    price = get_pricing(model)

    input_cost  = input_tokens  / 1_000_000 * price["input"]
    output_cost = output_tokens / 1_000_000 * price["output"]
    cache_r_cost = cache_read_tokens  / 1_000_000 * price.get("cache_read", 0)
    cache_w_cost = cache_write_tokens / 1_000_000 * price.get("cache_write", 0)

    # Cache savings = what input cost would have been WITHOUT cache
    cache_savings = cache_read_tokens / 1_000_000 * (price["input"] - price.get("cache_read", 0))

    total_cost = input_cost + output_cost + cache_r_cost + cache_w_cost

    with _db_lock:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH)
        _ensure_schema(conn)
        conn.execute(
            """INSERT INTO tokens VALUES
               (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(uuid.uuid4()),
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z",
                model,
                input_tokens, output_tokens,
                input_tokens + output_tokens,
                round(total_cost, 6),
                "proxy", "default", source_agent, operation,
                json.dumps(metadata or {}),
                str(uuid.uuid4()),
                source_agent, provider,
                cache_read_tokens, cache_write_tokens,
                round(cache_savings, 6),
                project, "",
            ),
        )
        conn.commit()
        conn.close()

    cache_info = ""
    if cache_read_tokens:
        cache_info = f" | cache_read={cache_read_tokens} (saved ${cache_savings:.4f})"
    if cache_write_tokens:
        cache_info += f" | cache_write={cache_write_tokens}"

    logger.info(
        f"[{source_agent}] [{provider}] {model} | "
        f"in={input_tokens} out={output_tokens} | ${total_cost:.4f}{cache_info}"
    )

    # Fire alerts non-blocking
    threading.Thread(
        target=_fire_alerts,
        args=(model, input_tokens, output_tokens, total_cost, source_agent),
        daemon=True,
    ).start()


def _fire_alerts(model, input_tokens, output_tokens, cost, source_agent):
    try:
        import sys
        sys.path.insert(0, str(Path.home() / ".claude"))
        from token_tracker.alerts import check_alerts
        check_alerts(model, input_tokens, output_tokens, cost, source_agent)
    except Exception:
        pass


class UniversalProxyHandler(BaseHTTPRequestHandler):

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length) if length else b""
        headers_dict = dict(self.headers)

        source_agent = extract_source_agent(headers_dict)
        project      = extract_project(headers_dict)
        auth         = headers_dict.get("authorization", "") or headers_dict.get("x-api-key", "")
        upstream_base, provider, real_path = detect_upstream(self.path, auth)
        target_url   = upstream_base + real_path

        # Dedup: skip if this exact request was logged within 5s (SDK patch + proxy overlap)
        if is_duplicate(body, source_agent):
            logger.debug(f"Dedup: skipping duplicate from {source_agent}")
            # Still forward the request, just don't double-log
            self._forward_silent(target_url, body, headers_dict, upstream_base)
            return

        # For OpenAI streaming: inject include_usage so we always get token counts
        send_body = body
        if "/chat/completions" in real_path and body:
            try:
                req_json = json.loads(body)
                if req_json.get("stream"):
                    req_json.setdefault("stream_options", {})["include_usage"] = True
                    send_body = json.dumps(req_json).encode()
            except Exception:
                pass

        fwd_headers = {
            k: v for k, v in self.headers.items()
            if k.lower() not in ("host", "content-length")
        }
        fwd_headers["Host"] = upstream_base.split("//")[-1].split("/")[0]
        fwd_headers["Content-Length"] = str(len(send_body))

        try:
            req = Request(target_url, data=send_body, method="POST", headers=fwd_headers)
            resp = urlopen(req, timeout=180)
            resp_headers = dict(resp.headers)
            is_stream = "text/event-stream" in resp_headers.get("content-type", "")

            self.send_response(resp.status)
            for k, v in resp_headers.items():
                if k.lower() not in ("transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.end_headers()

            if is_stream:
                if "/messages" in real_path:
                    self._stream_anthropic(resp, body, source_agent, provider, project)
                else:
                    self._stream_openai(resp, body, source_agent, provider, project)
            else:
                if "/messages" in real_path:
                    self._json_anthropic(resp, body, source_agent, provider, project)
                else:
                    self._json_openai(resp, body, source_agent, provider, project)

        except HTTPError as e:
            err_body = e.read()
            self.send_response(e.code)
            for k, v in dict(e.headers).items():
                if k.lower() not in ("transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(err_body)
        except URLError as e:
            logger.error(f"Upstream error [{provider}]: {e}")
            self.send_response(502)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": str(e)}).encode())

    def _forward_silent(self, target_url, body, headers_dict, upstream_base):
        """Forward request but don't log (dedup case)"""
        fwd_headers = {
            k: v for k, v in headers_dict.items()
            if k.lower() not in ("host", "content-length")
        }
        fwd_headers["Host"] = upstream_base.split("//")[-1].split("/")[0]
        fwd_headers["Content-Length"] = str(len(body))
        try:
            req = Request(target_url, data=body, method="POST", headers=fwd_headers)
            resp = urlopen(req, timeout=180)
            resp_headers = dict(resp.headers)
            self.send_response(resp.status)
            for k, v in resp_headers.items():
                if k.lower() not in ("transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.end_headers()
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                self.wfile.write(chunk)
        except (HTTPError, URLError) as e:
            code = getattr(e, "code", 502)
            self.send_response(code)
            self.end_headers()
            if hasattr(e, "read"):
                self.wfile.write(e.read())

    def _json_anthropic(self, resp, req_body, source_agent, provider, project):
        data = resp.read()
        self.wfile.write(data)
        try:
            parsed = json.loads(data)
            usage  = parsed.get("usage", {})
            model  = parsed.get("model", "unknown")
            try:
                model = json.loads(req_body).get("model", model)
            except Exception:
                pass
            log_usage(
                model, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                source_agent, provider, "messages",
                cache_read_tokens=usage.get("cache_read_input_tokens", 0),
                cache_write_tokens=usage.get("cache_creation_input_tokens", 0),
                project=project,
            )
        except Exception as e:
            logger.debug(f"Anthropic JSON parse: {e}")

    def _json_openai(self, resp, req_body, source_agent, provider, project):
        data = resp.read()
        self.wfile.write(data)
        try:
            parsed = json.loads(data)
            usage  = parsed.get("usage", {})
            model  = parsed.get("model", "unknown")
            try:
                model = json.loads(req_body).get("model", model)
            except Exception:
                pass
            in_tok  = usage.get("prompt_tokens", 0) or usage.get("input_tokens", 0)
            out_tok = usage.get("completion_tokens", 0) or usage.get("output_tokens", 0)
            cache_r = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
            if in_tok or out_tok:
                log_usage(model, in_tok, out_tok, source_agent, provider, "chat.completions",
                          cache_read_tokens=cache_r, project=project)
        except Exception as e:
            logger.debug(f"OpenAI JSON parse: {e}")

    def _stream_anthropic(self, resp, req_body, source_agent, provider, project):
        model = "unknown"
        try:
            model = json.loads(req_body).get("model", model)
        except Exception:
            pass
        in_tok = out_tok = cache_r = cache_w = 0
        buf = b""
        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            self.wfile.write(chunk)
            buf += chunk
            lines = buf.split(b"\n")
            buf = lines[-1]
            for line in lines[:-1]:
                text = line.decode("utf-8", errors="ignore").strip()
                if text.startswith("data: "):
                    try:
                        ev = json.loads(text[6:])
                        et = ev.get("type", "")
                        if et == "message_start":
                            u = ev.get("message", {}).get("usage", {})
                            in_tok  = u.get("input_tokens", 0)
                            cache_r = u.get("cache_read_input_tokens", 0)
                            cache_w = u.get("cache_creation_input_tokens", 0)
                            m = ev.get("message", {}).get("model")
                            if m:
                                model = m
                        elif et == "message_delta":
                            out_tok = ev.get("usage", {}).get("output_tokens", out_tok)
                    except Exception:
                        pass
        if in_tok or out_tok:
            log_usage(model, in_tok, out_tok, source_agent, provider, "messages",
                      {"stream": True}, cache_r, cache_w, project)

    def _stream_openai(self, resp, req_body, source_agent, provider, project):
        model = "unknown"
        try:
            model = json.loads(req_body).get("model", model)
        except Exception:
            pass
        in_tok = out_tok = cache_r = 0
        buf = b""
        while True:
            chunk = resp.read(4096)
            if not chunk:
                break
            self.wfile.write(chunk)
            buf += chunk
            lines = buf.split(b"\n")
            buf = lines[-1]
            for line in lines[:-1]:
                text = line.decode("utf-8", errors="ignore").strip()
                if text.startswith("data: ") and text != "data: [DONE]":
                    try:
                        ev    = json.loads(text[6:])
                        usage = ev.get("usage", {})
                        if usage:
                            in_tok  = usage.get("prompt_tokens", in_tok)
                            out_tok = usage.get("completion_tokens", out_tok)
                            cache_r = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", cache_r)
                        m = ev.get("model")
                        if m:
                            model = m
                    except Exception:
                        pass
        if in_tok or out_tok:
            log_usage(model, in_tok, out_tok, source_agent, provider, "chat.completions",
                      {"stream": True}, cache_r, 0, project)

    def do_GET(self):
        auth = self.headers.get("authorization", "") or self.headers.get("x-api-key", "")
        upstream_base, provider, real_path = detect_upstream(self.path, auth)
        target_url = upstream_base + real_path
        fwd_headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
        fwd_headers["Host"] = upstream_base.split("//")[-1].split("/")[0]
        try:
            req = Request(target_url, method="GET", headers=fwd_headers)
            resp = urlopen(req, timeout=30)
            self.send_response(resp.status)
            for k, v in dict(resp.headers).items():
                if k.lower() not in ("transfer-encoding", "connection"):
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(resp.read())
        except HTTPError as e:
            self.send_response(e.code)
            self.end_headers()
            self.wfile.write(e.read())
        except URLError:
            self.send_response(502)
            self.end_headers()

    def log_message(self, *_):
        pass


def start_proxy(host="localhost", port=9876):
    server = HTTPServer((host, port), UniversalProxyHandler)
    logger.info(f"Universal AI proxy {host}:{port} — Anthropic + OpenAI-compat")
    logger.info("Cache tracking: ✅  Dedup: ✅  Project attribution: ✅")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="localhost")
    p.add_argument("--port", type=int, default=9876)
    args = p.parse_args()
    start_proxy(args.host, args.port)
