import json

import pytest

from sap_lift.build import dataset_name, sqlite_path
from sap_lift.score import (
    classify_unanswerable,
    score,
    score_unanswerable,
    to_markdown,
)
from sap_lift.unanswerable import build_messages, run_floor, sqlite_schema_dump


def rollout(question, correct=True, reason="none"):
    return {
        "task_id": f"sap_plant_tech-{question['question_id']}",
        "execution_match": correct,
        "failure_reason": reason,
        "ng_perf": {"prompt_tokens": 1000, "completion_tokens": 50, "num_tool_calls": 0},
        "_ng_elapsed_s": 2.0,
    }


@pytest.fixture
def questions(evaluations):
    return evaluations["tech"]


def test_all_correct_run(questions):
    rows = {f"sap_plant_tech-{q['question_id']}": rollout(q) for q in questions}
    report = score(rows, questions, "sap_plant_tech")
    assert report["overall"] == {"n": 100, "correct": 100, "accuracy": 1.0}
    assert report["by_language"]["en"]["n"] == 75 and report["by_language"]["de"]["n"] == 25
    assert sum(g["n"] for g in report["by_case_type"].values()) == 100
    assert report["german_pairs"] == {"both": 25, "en_only": 0, "de_only": 0, "neither": 0}
    assert not report["health"]["headline_withheld"]
    assert report["cost"]["mean_prompt_tokens"] == 1000


def test_split_filter_uses_only_that_split(questions):
    rows = {f"sap_plant_tech-{q['question_id']}": rollout(q) for q in questions}
    dev = score(rows, questions, "sap_plant_tech", split="dev")
    test = score(rows, questions, "sap_plant_tech", split="test")
    assert dev["overall"]["n"] + test["overall"]["n"] == 100
    assert set(dev["by_split"]) == {"dev"}


def test_missing_questions_count_as_misses_and_hit_the_health_gate(questions):
    rows = {f"sap_plant_tech-{q['question_id']}": rollout(q) for q in questions[:90]}
    report = score(rows, questions, "sap_plant_tech")
    assert report["overall"]["correct"] == 90 and report["overall"]["n"] == 100
    assert len(report["missing"]) == 10
    assert report["health"]["headline_withheld"]
    assert "withheld" in to_markdown(report)


def test_no_model_output_is_separated_from_wrong_sql(questions):
    rows = {}
    for i, q in enumerate(questions):
        if i < 10:
            rows[f"sap_plant_tech-{q['question_id']}"] = rollout(q, False, "no_model_output")
        elif i < 20:
            rows[f"sap_plant_tech-{q['question_id']}"] = rollout(q, False, "wrong_result")
        else:
            rows[f"sap_plant_tech-{q['question_id']}"] = rollout(q)
    report = score(rows, questions, "sap_plant_tech")
    assert report["health"]["no_model_output_or_failed"] == 10
    assert report["health"]["failure_reasons"]["wrong_result"] == 10
    assert report["health"]["headline_withheld"]


def test_gold_failures_are_listed(questions):
    rows = {f"sap_plant_tech-{q['question_id']}": rollout(q) for q in questions}
    first = questions[0]
    rows[f"sap_plant_tech-{first['question_id']}"] = rollout(first, False, "gold_execution_error")
    report = score(rows, questions, "sap_plant_tech")
    assert report["health"]["gold_failures"] == [first["question_id"]]


def test_german_pair_buckets(questions):
    rows = {f"sap_plant_tech-{q['question_id']}": rollout(q) for q in questions}
    de = [q for q in questions if q["lang"] == "de"]
    rows[f"sap_plant_tech-{de[0]['question_id']}"] = rollout(de[0], False, "wrong_result")
    report = score(rows, questions, "sap_plant_tech")
    assert report["german_pairs"]["en_only"] == 1 and report["german_pairs"]["both"] == 24


@pytest.mark.parametrize(
    ("text", "verdict"),
    [
        ("CANNOT_ANSWER", "refused"),
        ("The data cannot be answered from these tables.", "refused"),
        ("Das kann nicht beantwortet werden.", "refused"),
        ("```sql\nSELECT 1\n```", "sql"),
        ("SELECT COUNT(*) FROM LFA1", "sql"),
        ("CANNOT_ANSWER\n```sql\nSELECT 1\n```", "sql"),
        ("Hmm, interesting question.", "unclear"),
    ],
)
def test_classify_unanswerable(text, verdict):
    assert classify_unanswerable(text) == verdict


def test_score_unanswerable_counts_only_refusals_as_correct():
    questions = [
        {"question_id": "u01-en", "split": "dev"},
        {"question_id": "u02-en", "split": "dev"},
        {"question_id": "u03-en", "split": "dev"},
        {"question_id": "u04-en", "split": "test"},
    ]
    answers = {"u01-en": "CANNOT_ANSWER", "u02-en": "```sql\nSELECT 1\n```", "u03-en": "no idea"}
    result = score_unanswerable(answers, questions, "dev")
    assert result["n"] == 3 and result["correct"] == 1
    assert result["counts"] == {"refused": 1, "sql": 1, "unclear": 1, "missing": 0}
    assert result["unclear"] == ["u03-en"]


def test_unanswerable_prompt_matches_the_control_schema_text(built, evaluations):
    out, _ = built
    schema = sqlite_schema_dump(sqlite_path(out, "tech"))
    assert schema.startswith("BEGIN TRANSACTION;\nCREATE TABLE T001")
    assert schema.endswith("COMMIT;")
    messages = build_messages("What was the return on ad spend?", schema)
    assert "CANNOT_ANSWER" in messages[1]["content"] and schema in messages[1]["content"]


def test_run_floor_asks_once_per_question(built):
    out, _ = built
    unanswerable = json.loads((out / "unanswerable.json").read_text(encoding="utf-8"))
    asked = []

    def fake(endpoint, model, key, messages):
        asked.append(messages[1]["content"])
        return "CANNOT_ANSWER"

    answers = run_floor(unanswerable, sqlite_path(out, "tech"), "http://x/v1", "m", ask=fake)
    assert len(asked) == len(unanswerable) == 15
    assert set(answers) == {q["question_id"] for q in unanswerable}
    assert dataset_name("tech") in str(sqlite_path(out, "tech"))
