"""Command line: `sap-lift build`."""

from __future__ import annotations

import argparse
from pathlib import Path

from .build import build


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
    args = parser.parse_args(argv)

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
