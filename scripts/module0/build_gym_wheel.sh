#!/usr/bin/env bash
# Build a wheel of the pinned nemo-gym so the Gym server environments can install it.
#
# Why: the eval repo pins nemo-gym to a git commit whose version is 0.7.0rc0.
# Gym builds one virtual environment per server and installs "nemo-gym==0.7.0rc0"
# from PyPI into each. PyPI has no 0.7.0rc0 (checked 2026-12-01), so the first
# Gym run fails with "no version of nemo-gym==0.7.0rc0". A local wheel fixes it:
# scripts/run_eval.py points uv at this folder through UV_FIND_LINKS.
#
#   EVAL_REPO=~/code/auto-ontology-eval bash scripts/module0/build_gym_wheel.sh
set -euo pipefail

EVAL_REPO="${EVAL_REPO:?set EVAL_REPO to your auto-ontology-eval checkout}"
DEST="${SAP_LIFT_WHEELS:-$HOME/.cache/sap-lift/wheels}"
PIN="$(grep -o 'NVIDIA-NeMo/Gym.git@[0-9a-f]*' "$EVAL_REPO/pyproject.toml" | head -1 | cut -d@ -f2)"
[[ -n "$PIN" ]] || { echo "could not read the nemo-gym pin from $EVAL_REPO/pyproject.toml" >&2; exit 1; }

if ls "$DEST"/nemo_gym-*.whl >/dev/null 2>&1; then
  echo "wheel already in $DEST:"; ls "$DEST"/nemo_gym-*.whl; exit 0
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
git clone --quiet https://github.com/NVIDIA-NeMo/Gym.git "$WORK/gym"
git -C "$WORK/gym" checkout --quiet "$PIN"
mkdir -p "$DEST"
uv build --wheel --out-dir "$DEST" "$WORK/gym"
ls -la "$DEST"
