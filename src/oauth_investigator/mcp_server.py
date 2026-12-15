"""Minimal MCP (stdio JSON-RPC) server exposing the three tool contracts.

The batch CLI and the live path already call the same functions; this wrapper
exists so an agent host can call them too, with the same versioned shape.
    tools/list  -> probe_composio, resolve_docs, extract_obligations
    tools/call  -> the matching function
"""

from __future__ import annotations

import json
import sys

from .cli import make_deps
from .composio import ComposioCatalog
from .extract import extract
from .resolve import discover, resolve
from .seeds import composio_slug


def _call(name: str, args: dict) -> dict:
    deps = make_deps()
    try:
        if name == "probe_composio":
            slug = args.get("slug", "")
            probe = deps.catalog.probe(slug, composio_slug(slug))
            return json.loads(probe.model_dump_json())
        if name == "resolve_docs":
            identity, seeds, attempts = resolve(args.get("query", ""), deps.fetcher)
            return {
                "app": json.loads(identity.model_dump_json()),
                "seeds": seeds,
                "attempts": [json.loads(a.model_dump_json()) for a in attempts],
            }
        if name == "extract_obligations":
            identity, seeds, _ = resolve(args.get("query", ""), deps.fetcher)
            docs = discover(identity, deps.fetcher, seeds=seeds)
            extraction = extract(docs.pages, tuple(identity.allowed_roots))
            return {
                "readable": docs.readable,
                "requirements": [json.loads(r.model_dump_json()) for r in extraction.requirements],
                "gates": [json.loads(g.model_dump_json()) for g in extraction.gates],
                "attempts": [json.loads(a.model_dump_json()) for a in docs.attempts],
            }
        return {"error": f"unknown tool '{name}'"}
    finally:
        deps.fetcher.close()


TOOLS = [
    {"name": "probe_composio", "description": "Probe Composio's public toolkit page for managed OAuth status.", "inputSchema": {"type": "object", "properties": {"slug": {"type": "string"}}, "required": ["slug"]}},
    {"name": "resolve_docs", "description": "Resolve an app name or docs URL to an identity and candidate docs URLs.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
    {"name": "extract_obligations", "description": "Fetch the provider's docs and extract anchored obligation quotes.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}},
]


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except ValueError:
            continue
        method = request.get("method")
        if method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = request.get("params", {})
            result = _call(params.get("name", ""), params.get("arguments", {}))
        else:
            result = {"error": f"unsupported method '{method}'"}
        print(json.dumps({"jsonrpc": "2.0", "id": request.get("id"), "result": result}), flush=True)


if __name__ == "__main__":
    main()
