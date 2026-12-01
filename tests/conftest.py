import json
import sqlite3
from pathlib import Path

import pytest

from sap_lift.build import build, dataset_name, sqlite_path
from sap_lift.schema import VARIANTS


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> tuple[Path, dict]:
    out = tmp_path_factory.mktemp("datasets")
    manifest = build(out, seed=42)
    return out, manifest


@pytest.fixture(scope="session")
def dbs(built):
    out, _ = built
    conns = {v: sqlite3.connect(str(sqlite_path(out, v))) for v in VARIANTS}
    yield conns
    for conn in conns.values():
        conn.close()


@pytest.fixture(scope="session")
def evaluations(built):
    out, _ = built
    return {
        v: json.loads((out / dataset_name(v) / "evaluation.json").read_text(encoding="utf-8"))
        for v in VARIANTS
    }
