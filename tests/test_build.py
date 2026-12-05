import json

from sap_lift.build import dataset_name
from sap_lift.questions import assign_splits


def test_evaluation_file_shape(evaluations):
    for variant, entries in evaluations.items():
        assert len(entries) == 100
        ids = [e["question_id"] for e in entries]
        assert ids == list(range(1, 101))
        for e in entries:
            assert e["db_id"] == dataset_name(variant)
            assert e["question"] and e["SQL"].lstrip().upper().startswith("SELECT")
            assert e["difficulty"] in {"plain", "cryptic", "definition", "multihop"}
            assert e["lang"] in {"en", "de"} and e["split"] in {"dev", "test"}
            assert e["evidence"] == ""


def test_dev_comes_first_and_ranges_are_contiguous(built, evaluations):
    _, manifest = built
    entries = evaluations["tech"]
    for variant in ("tech", "friendly"):
        ranges = manifest["variants"][variant]["index_ranges_0based_end_exclusive"]
        dev_start, dev_end = ranges["dev"]
        test_start, test_end = ranges["test"]
        assert dev_start == 0 and dev_end == test_start and test_end == len(entries)
        assert {e["split"] for e in entries[dev_start:dev_end]} == {"dev"}
        assert {e["split"] for e in entries[test_start:test_end]} == {"test"}


def test_german_questions_follow_their_base_split_and_share_gold_sql(evaluations):
    splits = assign_splits(42)
    entries = evaluations["tech"]
    en = {e["ref"]: e for e in entries if e["lang"] == "en"}
    de = [e for e in entries if e["lang"] == "de"]
    assert len(de) == 25
    for e in de:
        assert e["pair_of"] == e["ref"]
        assert e["split"] == splits[e["ref"]]
        assert e["SQL"] == en[e["ref"]]["SQL"]
        assert e["question"] != en[e["ref"]]["question"]
    assert any("ü" in e["question"] or "ä" in e["question"] or "ö" in e["question"] for e in de)


def test_unanswerable_file(built):
    out, manifest = built
    entries = json.loads((out / "unanswerable.json").read_text(encoding="utf-8"))
    assert len(entries) == 15 == manifest["unanswerable"]["questions"]
    assert all(e["expected"] == "cannot_answer" for e in entries)
    assert sum(1 for e in entries if e["split"] == "dev" and e["lang"] == "en") == 4
    assert sum(1 for e in entries if e["split"] == "test" and e["lang"] == "en") == 6
    assert len({e["question_id"] for e in entries}) == 15


def test_test_split_hash_covers_only_test_questions(built, evaluations):
    _, manifest = built
    assert (
        manifest["variants"]["tech"]["test_split_sha256"]
        != manifest["variants"]["friendly"]["test_split_sha256"]
    )
    assert len(manifest["variants"]["tech"]["test_split_sha256"]) == 64


def test_committed_datasets_match_a_fresh_build(built):
    """Guards the frozen test split: editing questions or data without a rebuild fails here."""
    from pathlib import Path

    committed = Path(__file__).resolve().parents[1] / "datasets"
    out, manifest = built
    assert json.loads((committed / "manifest.json").read_text(encoding="utf-8")) == manifest
    for name in ("sap_plant_tech", "sap_plant_friendly"):
        fresh = (out / name / "evaluation.json").read_bytes()
        assert (committed / name / "evaluation.json").read_bytes() == fresh
    assert (committed / "unanswerable.json").read_bytes() == (
        out / "unanswerable.json"
    ).read_bytes()
