#!/usr/bin/env python3
"""Run the schema-only (control) arm end to end with no API key and no cost.

A small local server plays the model: for each question it returns the gold SQL
(or a wrong query for every Nth question with --wrong-every). The real Gym
servers, the real SQL verifier and our scorer then run on it. If this passes,
the install, the Gym environments, the dataset layout, the gold SQL and the
scorer all work, and what is left to test is the model.

Run it with the eval repo's Python:

    export EVAL_REPO=~/code/auto-ontology-eval
    uv run --project "$EVAL_REPO" python scripts/dry_run.py --variant tech

It moves the eval repo's .env aside while it runs (so a real key and model URL
cannot be used by accident) and puts it back at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "src"))

import run_eval  # noqa: E402


def make_handler(gold: dict[str, str], wrong_every: int):
    state = {"n": 0}
    lock = threading.Lock()
    by_length = sorted(gold, key=len, reverse=True)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
            text = json.dumps(body, ensure_ascii=False)
            sql = next(
                (gold[q] for q in by_length if json.dumps(q, ensure_ascii=False)[1:-1] in text),
                "SELECT 1",
            )
            with lock:
                state["n"] += 1
                if wrong_every and state["n"] % wrong_every == 0:
                    sql = "SELECT 1"
            reply = {
                "id": "dry-run",
                "object": "chat.completion",
                "created": 0,
                "model": body.get("model", "dry-run"),
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": f"```sql\n{sql}\n```"},
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110},
            }
            data = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    return Handler


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--variant", choices=("tech", "friendly"), default="tech")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--wrong-every", type=int, default=0, help="answer every Nth call wrongly")
    parser.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args()

    eval_repo = run_eval.prepare(os.environ.get("EVAL_REPO", ""))
    name = f"sap_plant_{args.variant}"
    questions = json.loads((run_eval.OUR_DATASETS / name / "evaluation.json").read_text())
    gold = {q["question"]: q["SQL"] for q in questions}

    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(gold, args.wrong_every))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/v1"

    os.chdir(eval_repo)
    sys.path.insert(0, str(eval_repo))
    from auto_ontology_eval.gym.tasks import DATASETS, build_records, task_file, write_jsonl

    tasks = task_file(eval_repo, "schema_only")
    for stale in ("tasks_metrics.json", "tasks_prepare.jsonl", "tasks_metrics_conflict.json"):
        (tasks.parent / stale).unlink(missing_ok=True)
    count = write_jsonl(
        build_records(DATASETS[name], eval_repo, "schema_only", limit=args.limit), tasks
    )
    print(f"built {count} control tasks for {name}")

    out = eval_repo / "runs" / "dry-run" / f"control-{name}.jsonl"
    env_file = eval_repo / ".env"
    parked = eval_repo / ".env.dry-run-backup"
    if parked.exists():
        sys.exit(f"{parked} exists from an interrupted run. Move it back to .env, then retry.")
    if env_file.exists():
        env_file.rename(parked)
    env_file.write_text("DEFAULT_MODELS_API_KEY=dry-run\n")
    started = time.time()
    try:
        env = {
            **os.environ,
            "GYM_MODEL": "dry-run",
            "GYM_MODEL_URL": url,
            "GYM_CONCURRENCY": str(args.concurrency),
        }
        subprocess.run(
            ["./scripts/run_gym_arm.sh", "schema_only_sql", str(out.relative_to(eval_repo))],
            cwd=eval_repo,
            env=env,
            check=True,
        )
    finally:
        env_file.unlink(missing_ok=True)
        if parked.exists():
            parked.rename(env_file)
        server.shutdown()
    print(f"gym run took {time.time() - started:.0f}s")

    from sap_lift.score import load_rollouts, score, to_markdown

    wanted = questions[: args.limit] if args.limit else questions
    report = score(load_rollouts(out), wanted, name)
    print(to_markdown(report))
    if not args.wrong_every and report["overall"]["correct"] != report["overall"]["n"]:
        sys.exit("DRY RUN FAILED: gold answers did not all score as correct.")
    print("DRY RUN OK")


if __name__ == "__main__":
    main()
