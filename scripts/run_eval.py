#!/usr/bin/env python3
"""Run the auto-ontology-eval pipeline on the sap_plant datasets.

The harness knows only its built-in datasets and reads data from its own
checkout, and its Gym server processes import the dataset list themselves. So a
run-time registration in this process is not enough. This wrapper therefore:

1. applies `scripts/register-datasets.patch` to the eval checkout (two lines in
   `auto_ontology_eval/gym/tasks.py`; skipped when already applied),
2. links our datasets into the checkout's `datasets/` folder,
3. points uv at the local nemo-gym wheel (see `module0/build_gym_wheel.sh`),
4. hands over to the harness's own main().

Run it with the eval repo's Python so its packages are importable:

    export EVAL_REPO=~/code/auto-ontology-eval
    uv run --project "$EVAL_REPO" python scripts/run_eval.py \\
        --database-name sap_plant_tech --limit 5

All harness flags work as documented in its README (--start-index, --end-index,
--skip-ingest, --run-dir, ...).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

NAMES = ("sap_plant_tech", "sap_plant_friendly")
OUR_DATASETS = Path(__file__).resolve().parents[1] / "datasets"
PATCH = Path(__file__).resolve().parent / "register-datasets.patch"
WHEELS = Path(os.environ.get("SAP_LIFT_WHEELS", Path.home() / ".cache/sap-lift/wheels"))


def _git_apply(eval_repo: Path, *flags: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(eval_repo), "apply", *flags, str(PATCH)],
        capture_output=True,
    )
    return result.returncode == 0


def apply_patch(eval_repo: Path) -> None:
    if _git_apply(eval_repo, "--check", "--reverse"):
        return
    if not _git_apply(eval_repo, "--check"):
        sys.exit(
            f"{PATCH.name} does not apply to {eval_repo}. Check out the pinned eval "
            "commit (7eba11e) and discard other changes to gym/tasks.py."
        )
    _git_apply(eval_repo)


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


def use_local_wheel() -> None:
    if any(WHEELS.glob("nemo_gym-*.whl")):
        links = os.environ.get("UV_FIND_LINKS")
        os.environ["UV_FIND_LINKS"] = f"{WHEELS}{os.pathsep + links if links else ''}"


def prepare(eval_repo_arg: str) -> Path:
    eval_repo = Path(eval_repo_arg).expanduser()
    if not (eval_repo / "main.py").exists():
        sys.exit("Set EVAL_REPO to your auto-ontology-eval checkout.")
    eval_repo = eval_repo.resolve()
    apply_patch(eval_repo)
    link_datasets(eval_repo)
    use_local_wheel()
    return eval_repo


def main() -> None:
    eval_repo = prepare(os.environ.get("EVAL_REPO", ""))
    os.chdir(eval_repo)
    sys.path.insert(0, str(eval_repo))

    import main as harness

    harness.main()


if __name__ == "__main__":
    main()
