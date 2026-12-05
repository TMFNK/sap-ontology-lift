"""Command line: `sap-lift build`, `score`, `unanswerable`."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from .build import build
from .score import load_rollouts, score, score_unanswerable, to_markdown
from .unanswerable import run_floor


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sap-lift")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="generate the SQLite databases and question files")
    b.add_argument("--out", type=Path, default=Path("datasets"))
    b.add_argument("--seed", type=int, default=42)
    b.add_argument(
        "--declare-fks",
        action="store_true",
        help="declare foreign keys in the DDL (off by default, for a later ablation)",
    )

    sc = sub.add_parser("score", help="score a Gym rollout file against our question file")
    sc.add_argument("rollouts", type=Path, help="control.jsonl or treatment.jsonl from a run")
    sc.add_argument("--variant", choices=("tech", "friendly"), required=True)
    sc.add_argument("--split", choices=("dev", "test", "all"), default="all")
    sc.add_argument("--datasets", type=Path, default=Path("datasets"))
    sc.add_argument("--json", type=Path, help="also write the report as JSON")

    un = sub.add_parser("unanswerable", help="schema-only probe for the unanswerable questions")
    un.add_argument("--variant", choices=("tech", "friendly"), required=True)
    un.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    un.add_argument("--datasets", type=Path, default=Path("datasets"))
    un.add_argument("--endpoint", required=True, help="OpenAI-compatible base URL, ending in /v1")
    un.add_argument("--model", required=True)
    un.add_argument(
        "--key-env", default="OPENROUTER_API_KEY", help="env var that holds the API key"
    )
    un.add_argument("--out", type=Path, default=Path("artifacts/unanswerable"))

    args = parser.parse_args(argv)

    if args.command == "score":
        name = f"sap_plant_{args.variant}"
        questions = json.loads((args.datasets / name / "evaluation.json").read_text())
        report = score(load_rollouts(args.rollouts), questions, name, args.split)
        print(to_markdown(report))
        if args.json:
            args.json.parent.mkdir(parents=True, exist_ok=True)
            args.json.write_text(json.dumps(report, indent=2))
        return 0

    if args.command == "unanswerable":
        name = f"sap_plant_{args.variant}"
        questions = [
            q
            for q in json.loads((args.datasets / "unanswerable.json").read_text())
            if args.split == "all" or q["split"] == args.split
        ]
        db_path = args.datasets / name / name / f"{name}.sqlite"
        answers = run_floor(
            questions, db_path, args.endpoint, args.model, os.environ.get(args.key_env, "")
        )
        args.out.mkdir(parents=True, exist_ok=True)
        stem = args.out / f"{name}-{args.split}"
        stem.with_suffix(".answers.json").write_text(
            json.dumps(answers, indent=2, ensure_ascii=False)
        )
        result = score_unanswerable(answers, questions, args.split)
        stem.with_suffix(".score.json").write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2))
        return 0

    manifest = build(args.out, seed=args.seed, declare_fks=args.declare_fks)
    for variant, info in manifest["variants"].items():
        print(
            f"{variant}: {info['questions']} questions, db sha256 {info['sqlite_content_sha256'][:12]}"
        )
    print(f"unanswerable: {manifest['unanswerable']['questions']} questions")
    print(f"wrote {args.out}/manifest.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
