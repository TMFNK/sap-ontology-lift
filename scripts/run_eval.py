#!/usr/bin/env python3
"""Run the auto-ontology-eval pipeline on the sap_p2p datasets.

The harness knows only its built-in datasets and reads data from its own
checkout, so this wrapper links our datasets into that checkout, registers them,
and then hands over to the harness's own main(). Run it with the eval repo's
Python so its packages are importable:

    EVAL_REPO=~/code/auto-ontology-eval
    uv run --project "$EVAL_REPO" python scripts/run_eval.py \\
        --database-name sap_p2p_tech --limit 5

All harness flags work as documented in its README (--start-index, --end-index,
--skip-ingest, --run-dir, ...).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

NAMES = ("sap_p2p_tech", "sap_p2p_friendly")
OUR_DATASETS = Path(__file__).resolve().parents[1] / "datasets"


def link_datasets(eval_repo: Path) -> None:
    target_dir = eval_repo / "datasets"
    target_dir.mkdir(exist_ok=True)
    for name in NAMES:
        source = OUR_DATASETS / name
        sqlite = source / name / f"{name}.sqlite"
        if not sqlite.exists():
            sys.exit(f"{sqlite} is missing. Run `uv run sap-lift build` in this repo first.")
        link = target_dir / name
        if link.is_symlink() and link.resolve() == source.resolve():
            continue
        if link.exists() or link.is_symlink():
            sys.exit(f"{link} already exists and is not our link; remove it and retry.")
        link.symlink_to(source, target_is_directory=True)


def main() -> None:
    eval_repo = Path(os.environ.get("EVAL_REPO", "")).expanduser()
    if not (eval_repo / "main.py").exists():
        sys.exit("Set EVAL_REPO to your auto-ontology-eval checkout.")
    eval_repo = eval_repo.resolve()
    link_datasets(eval_repo)

    os.chdir(eval_repo)
    sys.path.insert(0, str(eval_repo))

    from auto_ontology_eval.gym.tasks import DATASETS, DatasetSpec

    for name in NAMES:
        DATASETS[name] = DatasetSpec(name, "sqlite", name)

    import main as harness

    harness.main()


if __name__ == "__main__":
    main()
