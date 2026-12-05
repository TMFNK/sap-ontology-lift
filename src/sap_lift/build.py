"""Build the datasets: SQLite files, evaluation files, unanswerable file, manifest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .generate import AS_OF, content_hash, generate_rows, row_counts, write_sqlite
from .questions import QUESTIONS, assign_splits, render_sql
from .schema import VARIANTS, Variant

DATASET_PREFIX = "sap_plant"


def dataset_name(variant: Variant) -> str:
    return f"{DATASET_PREFIX}_{variant}"


def sqlite_path(out: Path, variant: Variant) -> Path:
    name = dataset_name(variant)
    return out / name / name / f"{name}.sqlite"


def evaluation_entries(variant: Variant, seed: int) -> list[dict]:
    """Answerable questions, ordered dev (EN, DE) then test (EN, DE)."""
    splits = assign_splits(seed)
    db_id = dataset_name(variant)
    entries: list[dict] = []
    for split in ("dev", "test"):
        for lang in ("en", "de"):
            for q in QUESTIONS:
                if q.sql is None or splits[q.ref] != split:
                    continue
                text = q.en if lang == "en" else q.de
                if not text:
                    continue
                entries.append(
                    {
                        "db_id": db_id,
                        "question": text,
                        "evidence": "",
                        "SQL": render_sql(q.sql, variant),
                        "difficulty": q.case,
                        "ref": q.ref,
                        "persona": q.persona,
                        "lang": lang,
                        "split": split,
                        "pair_of": q.ref if lang == "de" else None,
                    }
                )
    for i, entry in enumerate(entries, start=1):
        entry["question_id"] = i
    return [{"question_id": e.pop("question_id"), **e} for e in entries]


def unanswerable_entries(seed: int) -> list[dict]:
    splits = assign_splits(seed)
    entries: list[dict] = []
    for split in ("dev", "test"):
        for lang in ("en", "de"):
            for q in QUESTIONS:
                if q.sql is not None or splits[q.ref] != split:
                    continue
                text = q.en if lang == "en" else q.de
                if not text:
                    continue
                entries.append(
                    {
                        "question_id": f"{q.ref}-{lang}",
                        "question": text,
                        "difficulty": "unanswerable",
                        "ref": q.ref,
                        "persona": q.persona,
                        "lang": lang,
                        "split": split,
                        "expected": "cannot_answer",
                    }
                )
    return entries


def _json_bytes(obj: object) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(out: Path, seed: int = 42, declare_fks: bool = False) -> dict:
    rows = generate_rows(seed)
    manifest: dict = {
        "seed": seed,
        "as_of": AS_OF.isoformat(),
        "declare_fks": declare_fks,
        "row_counts": row_counts(rows),
        "variants": {},
        "unanswerable": {},
    }
    for variant in VARIANTS:
        name = dataset_name(variant)
        db_file = sqlite_path(out, variant)
        write_sqlite(rows, db_file, variant, declare_fks)
        entries = evaluation_entries(variant, seed)
        eval_bytes = _json_bytes(entries)
        (out / name).mkdir(parents=True, exist_ok=True)
        (out / name / "evaluation.json").write_bytes(eval_bytes)

        bounds: dict[str, list[int]] = {}
        for split in ("dev", "test"):
            idx = [i for i, e in enumerate(entries) if e["split"] == split]
            bounds[split] = [idx[0], idx[-1] + 1]
        test_bytes = _json_bytes([e for e in entries if e["split"] == "test"])
        manifest["variants"][variant] = {
            "dataset": name,
            "sqlite_content_sha256": content_hash(db_file),
            "evaluation_sha256": _sha(eval_bytes),
            "test_split_sha256": _sha(test_bytes),
            "questions": len(entries),
            "index_ranges_0based_end_exclusive": bounds,
        }

    unanswerable = unanswerable_entries(seed)
    una_bytes = _json_bytes(unanswerable)
    (out / "unanswerable.json").write_bytes(una_bytes)
    manifest["unanswerable"] = {"sha256": _sha(una_bytes), "questions": len(unanswerable)}
    (out / "manifest.json").write_bytes(_json_bytes(manifest))
    return manifest
