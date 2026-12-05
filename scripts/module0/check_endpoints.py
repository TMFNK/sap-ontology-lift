#!/usr/bin/env python3
"""Module 0 endpoint checks. Standard library only, so it runs before any install.

    python scripts/module0/check_endpoints.py openrouter
    python scripts/module0/check_endpoints.py local

`openrouter` needs OPENROUTER_API_KEY. It checks each chat model for plain
replies, tool calls and JSON-schema output, then the embedding model (vector
size and whether ranking works) and the rerank model.

`local` checks an OpenAI-compatible llama-server for the same three chat
abilities and measures speed.

Every run prints a table and writes a JSON file under artifacts/module0/.
Nothing here fails the shell: read the PASS / WARN / FAIL lines.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

OPENROUTER_BASE = "https://openrouter.ai/api/v1"
DEFAULT_CHAT_MODELS = (
    "nvidia/nemotron-3.5-lightning",
    "deepseek/deepseek-v4-flash",
    "anthropic/claude-haiku-5.5",
)
DEFAULT_EMBED_MODEL = "nvidia/nemotron-3.5-embed-1b:free"
DEFAULT_RERANK_MODEL = "nvidia/nemotron-3.5-rerank-8b:free"
EXPECTED_EMBED_DIMS = 2048

RUN_SQL_TOOL = {
    "type": "function",
    "function": {
        "name": "run_sql",
        "description": "Run one read-only SQL query and return the rows.",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
}

SQL_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "sql_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
}

# Passages look like column descriptions an ontology would store. Each query has
# exactly one right passage, so top-1 accuracy is easy to read.
PASSAGES = [
    "EQUI.EQUNR: equipment number, the key of the machine master table.",
    "AFIH.AUFNR: maintenance order number, the key of the maintenance order header.",
    "ZMDE.ZSTAT: machine state per time interval; U means an unplanned stop.",
    "EQUI.ABCKZ: ABC indicator; class A marks a machine as critical for production.",
    "AFKO.IASMG: scrap quantity booked on the production order.",
    "T001W.NAME1: name of the plant.",
]
QUERIES = [
    ("which column holds the machine number", 0),
    ("header table of maintenance orders", 1),
    ("is the machine stopped because of a fault", 2),
    ("how critical is a machine for production", 3),
    ("how many parts were thrown away on the order", 4),
    ("factory site name", 5),
]
RERANK_QUERY = "which column tells me a machine is critical for production"


def post(url: str, key: str, body: dict, timeout: float = 180.0) -> tuple[int, dict]:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {key}"} if key else {}),
        },
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            text = error.read().decode(errors="replace")
            if error.code == 429 and attempt < 2:
                time.sleep(20 * (attempt + 1))
                continue
            try:
                return error.code, json.loads(text)
            except json.JSONDecodeError:
                return error.code, {"raw": text[:500]}
        except (urllib.error.URLError, TimeoutError) as error:
            return 0, {"error": str(error)}
    return 0, {"error": "retries exhausted"}


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def line(status: str, name: str, detail: str) -> dict:
    print(f"{status:<5} {name:<52} {detail}")
    return {"status": status, "check": name, "detail": detail}


def chat_checks(base: str, key: str, model: str, *, openrouter: bool, tag: str) -> list[dict]:
    results: list[dict] = []
    extra = {"usage": {"include": True}} if openrouter else {}

    def call(messages: list[dict], **kwargs) -> tuple[int, dict, float]:
        started = time.time()
        status, body = post(
            f"{base}/chat/completions",
            key,
            {"model": model, "messages": messages, "max_tokens": 1500, **extra, **kwargs},
        )
        return status, body, time.time() - started

    def message(body: dict) -> dict:
        try:
            return body["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            return {}

    def usage_text(body: dict, seconds: float) -> str:
        usage = body.get("usage") or {}
        out = usage.get("completion_tokens")
        parts = [f"{seconds:.1f}s"]
        if usage.get("prompt_tokens") is not None:
            parts.append(f"in={usage['prompt_tokens']} out={out}")
        if out and seconds > 0:
            parts.append(f"{out / seconds:.1f} tok/s")
        if usage.get("cost") is not None:
            parts.append(f"cost=${usage['cost']:.6f}")
        return " ".join(parts)

    name = f"{tag} plain reply"
    status, body, seconds = call([{"role": "user", "content": "Reply with the single word: ready"}])
    text = (message(body).get("content") or "").strip().lower()
    if status == 200 and "ready" in text:
        results.append(line("PASS", name, usage_text(body, seconds)))
    else:
        results.append(
            line("FAIL", name, f"http={status} reply={text[:60]!r} {json.dumps(body)[:200]}")
        )
        return results

    name = f"{tag} tool call"
    status, body, seconds = call(
        [{"role": "user", "content": "How many rows does table LFA1 have? Use the tool."}],
        tools=[RUN_SQL_TOOL],
        tool_choice="auto",
    )
    calls = message(body).get("tool_calls") or []
    try:
        arguments = json.loads(calls[0]["function"]["arguments"]) if calls else {}
    except (KeyError, json.JSONDecodeError):
        arguments = {}
    if status == 200 and "query" in arguments:
        results.append(
            line("PASS", name, f"{usage_text(body, seconds)} query={arguments['query'][:50]!r}")
        )
    else:
        results.append(
            line("FAIL", name, f"http={status} calls={len(calls)} {json.dumps(body)[:200]}")
        )

    name = f"{tag} JSON-schema output"
    status, body, seconds = call(
        [
            {
                "role": "user",
                "content": "Write a SQL query that counts the rows of table LFA1. Answer as JSON.",
            }
        ],
        response_format=SQL_SCHEMA,
    )
    try:
        parsed = json.loads(message(body).get("content") or "")
    except json.JSONDecodeError:
        parsed = {}
    if status == 200 and isinstance(parsed.get("sql"), str):
        results.append(
            line("PASS", name, f"{usage_text(body, seconds)} sql={parsed['sql'][:50]!r}")
        )
    else:
        results.append(line("WARN", name, f"http={status} {json.dumps(body)[:200]}"))
    return results


def embed_call(base: str, key: str, model: str, texts: list[str], input_type: str | None):
    body: dict = {"model": model, "input": texts}
    if input_type:
        body["input_type"] = input_type
    status, response = post(f"{base}/embeddings", key, body)
    try:
        vectors = [row["embedding"] for row in sorted(response["data"], key=lambda r: r["index"])]
    except (KeyError, TypeError):
        return status, response, []
    return status, response, vectors


def embedding_checks(base: str, key: str, model: str) -> list[dict]:
    results: list[dict] = []
    name = "embedding vector size"
    status, response, vectors = embed_call(base, key, model, ["machine equipment number"], None)
    if not vectors:
        results.append(line("FAIL", name, f"http={status} {json.dumps(response)[:250]}"))
        return results
    size = len(vectors[0])
    verdict = "PASS" if size == EXPECTED_EMBED_DIMS else "FAIL"
    results.append(
        line(
            verdict,
            name,
            f"{size} (Auto Ontology's column is {EXPECTED_EMBED_DIMS}; a different size needs a code patch)",
        )
    )

    modes = (
        ("input_type field", True, False),
        ("text prefix", False, True),
        ("plain text", False, False),
    )
    accuracy: dict[str, float] = {}
    for label, use_type, use_prefix in modes:
        passages = [(f"passage: {p}" if use_prefix else p) for p in PASSAGES]
        queries = [(f"query: {q}" if use_prefix else q) for q, _ in QUERIES]
        _, _, passage_vectors = embed_call(
            base, key, model, passages, "passage" if use_type else None
        )
        _, _, query_vectors = embed_call(base, key, model, queries, "query" if use_type else None)
        if not passage_vectors or not query_vectors:
            results.append(line("FAIL", f"embedding ranking ({label})", "no vectors returned"))
            continue
        hits = 0
        for (_, expected), vector in zip(QUERIES, query_vectors, strict=False):
            scores = [cosine(vector, passage) for passage in passage_vectors]
            hits += int(scores.index(max(scores)) == expected)
        accuracy[label] = hits / len(QUERIES)
        results.append(line("INFO", f"embedding ranking ({label})", f"top-1 {hits}/{len(QUERIES)}"))

    best = max(accuracy.values(), default=0.0)
    typed = accuracy.get("input_type field", 0.0)
    if typed >= 5 / 6:
        verdict, detail = (
            "PASS",
            "the input_type field works through this endpoint; no patch needed",
        )
    elif best >= 5 / 6:
        verdict, detail = (
            "WARN",
            "input_type is ignored here but a text prefix works; Auto Ontology needs a patch (see runbook, step 6)",
        )
    else:
        verdict, detail = "FAIL", "no mode ranks well; do not use this embedding path"
    results.append(line(verdict, "embedding ranking verdict", detail))
    return results


def rerank_checks(base: str, key: str, model: str) -> list[dict]:
    status, response = post(
        f"{base}/rerank",
        key,
        {"model": model, "query": RERANK_QUERY, "documents": PASSAGES, "top_n": 3},
    )
    try:
        results = response["results"]
        top = max(results, key=lambda r: r["relevance_score"])["index"]
    except (KeyError, TypeError, ValueError):
        return [line("FAIL", "rerank", f"http={status} {json.dumps(response)[:250]}")]
    verdict = "PASS" if top == 3 else "WARN"
    return [
        line(
            verdict,
            "rerank top-1",
            f"index={top} (expected 3); response uses results[].relevance_score as Auto Ontology expects",
        )
    ]


def run_openrouter(args: argparse.Namespace) -> list[dict]:
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        sys.exit("Set OPENROUTER_API_KEY first.")
    base = os.environ.get("OPENROUTER_BASE", OPENROUTER_BASE)
    models = [
        m for m in os.environ.get("M0_CHAT_MODELS", ",".join(DEFAULT_CHAT_MODELS)).split(",") if m
    ]
    results: list[dict] = []
    for model in models:
        results += chat_checks(base, key, model, openrouter=True, tag=model)
    results += embedding_checks(base, key, os.environ.get("M0_EMBED_MODEL", DEFAULT_EMBED_MODEL))
    results += rerank_checks(base, key, os.environ.get("M0_RERANK_MODEL", DEFAULT_RERANK_MODEL))
    return results


def run_local(args: argparse.Namespace) -> list[dict]:
    base = os.environ.get("LOCAL_ENDPOINT", "http://127.0.0.1:8080/v1")
    model = os.environ.get("LOCAL_MODEL", "local")
    return chat_checks(
        base, os.environ.get("LOCAL_API_KEY", ""), model, openrouter=False, tag=f"local:{model}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("target", choices=("openrouter", "local"))
    parser.add_argument("--out", help="JSON output path (default artifacts/module0/<target>.json)")
    args = parser.parse_args()

    results = run_openrouter(args) if args.target == "openrouter" else run_local(args)

    out = Path(args.out or f"artifacts/module0/{args.target}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(
            {"target": args.target, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "results": results},
            indent=2,
        )
    )
    counts = {s: sum(r["status"] == s for r in results) for s in ("PASS", "WARN", "FAIL")}
    print(f"\n{counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail. Saved {out}")


if __name__ == "__main__":
    main()
