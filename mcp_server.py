#!/usr/bin/env python3
"""Standalone & Desktop-Forwarding Global MCP Server for 瓜瓜带货大师 (`mcp_server.py`).

Supports:
1. Stdio MCP mode (default, for Codex CLI / Claude / Antigravity):
   - If the desktop workstation (`127.0.0.1:8766`) is running, transparently forwards to live UI!
   - Otherwise executes directly against local headless `Service` so MCP works 24/7 even with UI closed!
2. Standalone HTTP daemon mode (`--http --port 8766`).
3. Automatic 24-hour idle process termination so abandoned agent connections never leak memory.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time
import urllib.request
import uuid

os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_ENV_PEER_ROOT = os.environ.get("GUAGUA_PEER_ROOT", "").strip()
if _ENV_PEER_ROOT and (Path(_ENV_PEER_ROOT) / "models" / "hub").is_dir():
    os.environ.setdefault("HF_HOME", str(Path(_ENV_PEER_ROOT) / "models" / "hub"))
else:
    os.environ.setdefault("HF_HOME", str(ROOT / "models" / "hub"))

from guashop_app.config import DATA, MCP_HOST, MCP_PORT, Store
from guashop_app.mcp_hub import LiveHttpMcpServer, handle_jsonrpc_message
from guashop_app.service import Service

MAX_IDLE_SECONDS = 24 * 3600.0


def _resolve_live_desktop_port() -> int:
    pfile = DATA / "mcp-active-port.json"
    if pfile.is_file():
        try:
            info = json.loads(pfile.read_text(encoding="utf-8"))
            p = int(info.get("port") or 0)
            if p > 0:
                return p
        except Exception:
            pass
    return MCP_PORT


def _try_forward_to_live_desktop(msg: dict, session_id: str) -> dict | None:
    live_port = _resolve_live_desktop_port()
    url = f"http://{MCP_HOST}:{live_port}/mcp"
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=raw,
        headers={"Content-Type": "application/json", "Mcp-Session-Id": session_id},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=600.0) as resp:
            if resp.status == 202:
                return None
            body = resp.read().decode("utf-8")
            return json.loads(body) if body.strip() else None
    except Exception:
        return "__FALLBACK_LOCAL__"  # type: ignore[return-value]


def run_stdio_server() -> int:
    session_id = f"stdio_{os.getpid()}_{uuid.uuid4().hex[:6]}"
    last_activity = [time.monotonic()]
    local_service: list[Service | None] = [None]

    def _idle_watchdog() -> None:
        while True:
            time.sleep(60.0)
            if time.monotonic() - last_activity[0] > MAX_IDLE_SECONDS:
                os._exit(0)

    threading.Thread(target=_idle_watchdog, daemon=True, name="guashop-mcp-idle-reaper").start()

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        last_activity[0] = time.monotonic()
        try:
            msg = json.loads(line)
        except ValueError:
            continue

        forwarded = _try_forward_to_live_desktop(msg, session_id)
        if forwarded == "__FALLBACK_LOCAL__":
            if local_service[0] is None:
                local_service[0] = Service(Store(DATA))
            resp = handle_jsonrpc_message(local_service[0], msg, session_id=session_id)
        else:
            resp = forwarded

        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="瓜瓜带货大师 Global MCP Server")
    parser.add_argument("--http", action="store_true", help="Run standalone HTTP MCP server on 127.0.0.1:8766")
    parser.add_argument("--port", type=int, default=MCP_PORT)
    args = parser.parse_args()

    if args.http:
        svc = Service(Store(DATA))
        srv = LiveHttpMcpServer(svc, host=MCP_HOST, port=args.port)
        actual_port = srv.start()
        print(f"瓜瓜带货大师 HTTP MCP 已启动：http://{MCP_HOST}:{actual_port}/mcp", flush=True)
        last_act = time.monotonic()
        try:
            while True:
                time.sleep(30.0)
                if time.monotonic() - last_act > MAX_IDLE_SECONDS and not svc.list_jobs():
                    break
        except KeyboardInterrupt:
            pass
        finally:
            srv.stop()
        return 0

    return run_stdio_server()


if __name__ == "__main__":
    raise SystemExit(main())
