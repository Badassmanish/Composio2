"""Vercel function: the live investigator and the static artifact, in one place.

Free-plan functions have a short time limit, so the live run is one bounded stage
(`POST /api/stage/read`) with an 8-second deadline inside the function. GET serves
the landing page and the single-file report from the deployment itself.

Routes:
    GET  /                        the live investigator page
    GET  /artifacts/library.html  the full library, cold runs and ledger
    GET  /api/health              a small JSON liveness check
    POST /api/stage/read          {"query": "..."} -> the whole result as JSON
    POST /api/stage/resolve       {"query": "..."} -> identity and docs seeds
    POST /api/stage/render        {"result": {...}} -> single-file HTML
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from oauth_investigator.cli import make_deps  # noqa: E402
from oauth_investigator.machine import investigate  # noqa: E402
from oauth_investigator.render import render_artifact  # noqa: E402
from oauth_investigator.resolve import resolve  # noqa: E402

STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/artifacts/library.html": ("artifacts/library.html", "text/html; charset=utf-8"),
}


class handler(BaseHTTPRequestHandler):  # noqa: N801 - Vercel's expected name
    server_version = "oauth-investigator/1.0"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "public, max-age=0, must-revalidate")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0].rstrip("/") or "/"
        if path == "/api/health":
            self._json(200, {"status": "ok", "engine": "deterministic", "console_status": "console-test-pending"})
            return
        entry = STATIC.get(path)
        if entry is None:
            self._json(404, {"error": f"no route for {path}"})
            return
        relative, content_type = entry
        try:
            body = (ROOT / relative).read_bytes()
        except OSError:
            self._json(500, {"error": f"{relative} is missing from the deployment"})
            return
        self._send(200, body, content_type)

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._json(400, {"error": "body must be JSON"})
            return
        stage = self.path.rstrip("/").split("/")[-1]
        deps = make_deps()
        try:
            if stage == "resolve":
                identity, seeds, attempts = resolve(payload.get("query", ""), deps.fetcher)
                body = {
                    "app": json.loads(identity.model_dump_json()),
                    "seeds": seeds,
                    "attempts": [json.loads(a.model_dump_json()) for a in attempts],
                }
            elif stage == "read":
                result = investigate(payload.get("query", ""), deps, deadline_s=8.0)
                body = json.loads(result.model_dump_json())
            elif stage == "render":
                from oauth_investigator.contracts import InvestigationResult

                result = InvestigationResult.model_validate(payload["result"])
                body = {"html": render_artifact([result])}
            else:
                self._json(404, {"error": f"unknown stage '{stage}'"})
                return
            status = 200
        except Exception as exc:  # noqa: BLE001
            body = {"error": f"{exc.__class__.__name__}: {exc}"}
            status = 500
        finally:
            deps.fetcher.close()
        self._json(status, body)
