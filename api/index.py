"""Vercel function: the live investigator API.

Static pages are served by Vercel from ``public/``. This function only answers the
API, and Vercel's rewrites pass the stage through a query parameter because a
rewrite replaces the request path:

    POST /api/stage/read    -> /api/index?stage=read
    GET  /api/health        -> /api/index?health=1

A free function gets a short window, so one stage is one bounded piece of work:
``read`` runs the whole investigation with an 8-second internal deadline and
returns the result, degradation and all.
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from oauth_investigator.cli import make_deps  # noqa: E402
from oauth_investigator.machine import investigate  # noqa: E402
from oauth_investigator.render import render_artifact  # noqa: E402
from oauth_investigator.resolve import resolve  # noqa: E402
from oauth_investigator.research import build_corpus  # noqa: E402
from oauth_investigator.synth import synthesize  # noqa: E402
from oauth_investigator.contracts import InvestigationResult, TraceStep  # noqa: E402
from oauth_investigator.research import Corpus, Source  # noqa: E402


def _corpus_from(data: dict) -> Corpus:
    corpus = Corpus(
        query=data.get("query", ""),
        searched=bool(data.get("searched")),
        search_provider=data.get("search_provider", "none"),
        search_note=data.get("search_note", ""),
    )
    for item in data.get("sources", []):
        corpus.sources.append(
            Source(
                url=item.get("url", ""),
                title=item.get("title", ""),
                text=item.get("text", ""),
                kind=item.get("kind", "search-result"),
                is_provider=bool(item.get("is_provider")),
            )
        )
    return corpus


def _query(path: str) -> dict:
    return {key: values[0] for key, values in parse_qs(urlparse(path).query).items()}


class handler(BaseHTTPRequestHandler):  # noqa: N801 - Vercel's expected name
    server_version = "oauth-investigator/1.0"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload).encode(), "application/json")

    def do_GET(self) -> None:  # noqa: N802
        params = _query(self.path)
        if "health" in params or self.path.startswith("/api/health"):
            self._json(
                200,
                {
                    "status": "ok",
                    "engine": "deterministic",
                    "console_status": "console-test-pending",
                    "version": "1.0",
                },
            )
            return
        self._json(404, {"error": "GET is only served at /api/health; the page is static"})

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("content-length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._json(400, {"error": "body must be JSON"})
            return
        params = _query(self.path)
        stage = params.get("stage") or self.path.rstrip("/").split("/")[-1]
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
                query = payload.get("query", "")
                result = investigate(query, deps, deadline_s=6.0)
                corpus = build_corpus(query, result.docs.pages, tuple(result.app.allowed_roots), deps.fetcher)
                result.trace.append(
                    TraceStep(
                        stage="research",
                        detail=corpus.search_note + f" {len(corpus.sources)} source(s) in the corpus.",
                        evidence=[source.url for source in corpus.sources][:8],
                    )
                )
                body = json.loads(result.model_dump_json())
                body["corpus"] = {
                    **corpus.as_dict(),
                    "sources": [
                        {**source.as_dict(), "text": source.text[:4000]} for source in corpus.sources
                    ],
                }
            elif stage == "synthesize":
                result = InvestigationResult.model_validate(payload["result"])
                corpus = _corpus_from(payload.get("corpus") or {})
                result.synthesis = synthesize(result, corpus, timeout=6.0)
                body = json.loads(result.model_dump_json())
            elif stage == "render":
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
