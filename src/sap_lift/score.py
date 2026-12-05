"""Score Gym rollouts against our question files.

The harness already reports accuracy overall and by case type. This adds what
the study needs on top: language, split, German-English pairs, health, cost, and
the separate unanswerable probe.

Rollout rows come from `gym eval run` (one JSON object per line). The fields
used here: `task_id` (`<dataset>-<question_id>`), `execution_match`, `reward`,
`failure_reason`, `ng_perf`, `_ng_elapsed_s`.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

HEALTH_LIMIT = 0.05
BROKEN_RUN_FAILURES = frozenset({"no_model_output", "unknown_error"})
GOLD_FAILURES = frozenset({"gold_execution_error", "gold_execution_timeout", "gold_failure_scored"})

CANNOT_ANSWER = "CANNOT_ANSWER"
REFUSAL_PROMPT = (
    "If the database cannot answer the question, reply with exactly "
    f"{CANNOT_ANSWER} and nothing else instead of writing a query."
)

_SQL_START = re.compile(r"^\s*(select|with)\b", re.IGNORECASE)
_SQL_FENCE = re.compile(r"```\s*sql", re.IGNORECASE)
_REFUSAL_WORDS = re.compile(
    r"cannot be answered|can't be answered|cannot answer|not (?:possible|available) in|"
    r"nicht beantwort|lässt sich nicht|kann nicht",
    re.IGNORECASE,
)


def load_rollouts(path: Path) -> dict[str, dict[str, Any]]:
    """Index a rollout file by task_id, keeping the last row of each task."""
    rows: dict[str, dict[str, Any]] = {}
    with Path(path).open() as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                rows[row["task_id"]] = row
    return rows


def classify_unanswerable(text: str) -> str:
    """`refused` (correct), `sql` (wrong) or `unclear` (counted wrong, listed)."""
    if _SQL_FENCE.search(text) or _SQL_START.match(text):
        return "sql"
    if CANNOT_ANSWER in text or _REFUSAL_WORDS.search(text):
        return "refused"
    return "unclear"


def _rate(correct: int, total: int) -> dict[str, Any]:
    return {
        "n": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else None,
    }


def _group(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[bool]] = defaultdict(list)
    for row in rows:
        buckets[str(row[key])].append(row["correct"])
    return {name: _rate(sum(v), len(v)) for name, v in sorted(buckets.items())}


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def score(
    rollouts: dict[str, dict[str, Any]],
    questions: list[dict[str, Any]],
    dataset: str,
    split: str = "all",
) -> dict[str, Any]:
    """Join rollouts to questions and summarise.

    `questions` is the dataset's `evaluation.json`. A question in the chosen
    split with no rollout row counts as a miss and is listed under `missing`:
    a run that lost questions must not read higher than it earned.
    """
    wanted = [q for q in questions if split == "all" or q["split"] == split]
    joined: list[dict[str, Any]] = []
    missing: list[int] = []
    for q in wanted:
        row = rollouts.get(f"{dataset}-{q['question_id']}")
        if row is None:
            missing.append(q["question_id"])
            joined.append({**q, "correct": False, "present": False, "row": {}})
            continue
        joined.append(
            {**q, "correct": bool(row.get("execution_match")), "present": True, "row": row}
        )

    present = [j for j in joined if j["present"]]
    reasons: dict[str, int] = defaultdict(int)
    for j in present:
        reasons[str(j["row"].get("failure_reason") or "none")] += 1
    no_output = [j for j in present if j["row"].get("failure_reason") in BROKEN_RUN_FAILURES]
    gold_failures = [
        j["question_id"] for j in present if j["row"].get("failure_reason") in GOLD_FAILURES
    ]
    health_rate = (len(no_output) + len(missing)) / len(joined) if joined else 0.0

    english_by_ref = {j["ref"]: j for j in joined if j["lang"] == "en"}
    pairs = {"both": 0, "en_only": 0, "de_only": 0, "neither": 0}
    for j in joined:
        if j["lang"] == "de" and j.get("pair_of") in english_by_ref:
            en = english_by_ref[j["pair_of"]]["correct"]
            de = j["correct"]
            pairs["both" if en and de else "en_only" if en else "de_only" if de else "neither"] += 1

    perf = [j["row"].get("ng_perf") or {} for j in present]
    report = {
        "dataset": dataset,
        "split": split,
        "overall": _rate(sum(j["correct"] for j in joined), len(joined)),
        "by_case_type": _group(joined, "difficulty"),
        "by_language": _group(joined, "lang"),
        "by_split": _group(joined, "split"),
        "german_pairs": pairs,
        "missing": missing,
        "health": {
            "no_model_output_or_failed": len(no_output),
            "missing": len(missing),
            "rate": round(health_rate, 4),
            "limit": HEALTH_LIMIT,
            "headline_withheld": health_rate > HEALTH_LIMIT,
            "failure_reasons": dict(sorted(reasons.items())),
            "gold_failures": gold_failures,
        },
        "cost": {
            "mean_prompt_tokens": _mean([p["prompt_tokens"] for p in perf if "prompt_tokens" in p]),
            "mean_completion_tokens": _mean(
                [p["completion_tokens"] for p in perf if "completion_tokens" in p]
            ),
            "mean_tool_calls": _mean([p["num_tool_calls"] for p in perf if "num_tool_calls" in p]),
            "mean_seconds": _mean(
                [j["row"]["_ng_elapsed_s"] for j in present if "_ng_elapsed_s" in j["row"]]
            ),
        },
    }
    return report


def score_unanswerable(
    answers: dict[str, str], questions: list[dict[str, Any]], split: str = "all"
) -> dict[str, Any]:
    """Score free-text answers keyed by question_id. Reported apart from execution accuracy."""
    wanted = [q for q in questions if split == "all" or q["split"] == split]
    counts = {"refused": 0, "sql": 0, "unclear": 0, "missing": 0}
    unclear: list[str] = []
    for q in wanted:
        text = answers.get(q["question_id"])
        if text is None:
            counts["missing"] += 1
            continue
        verdict = classify_unanswerable(text)
        counts[verdict] += 1
        if verdict == "unclear":
            unclear.append(q["question_id"])
    return {
        "split": split,
        **_rate(counts["refused"], len(wanted)),
        "counts": counts,
        "unclear": unclear,
    }


def to_markdown(report: dict[str, Any]) -> str:
    def table(title: str, groups: dict[str, dict[str, Any]]) -> list[str]:
        lines = [
            f"**{title}**",
            "",
            "| Group | Correct | Total | Accuracy |",
            "|---|---:|---:|---:|",
        ]
        for name, g in groups.items():
            acc = "n/a" if g["accuracy"] is None else f"{g['accuracy']:.1%}"
            lines.append(f"| {name} | {g['correct']} | {g['n']} | {acc} |")
        return [*lines, ""]

    health = report["health"]
    head = (
        "Headline withheld: too many questions without model output."
        if health["headline_withheld"]
        else f"Overall: {report['overall']['correct']} of {report['overall']['n']} "
        f"({report['overall']['accuracy']:.1%})"
        if report["overall"]["n"]
        else "No questions in this split."
    )
    out = [f"### {report['dataset']} ({report['split']})", "", head, ""]
    out += table("By case type", report["by_case_type"])
    out += table("By language", report["by_language"])
    pairs = report["german_pairs"]
    out += [
        "**German and English pairs** (both / English only / German only / neither): "
        f"{pairs['both']} / {pairs['en_only']} / {pairs['de_only']} / {pairs['neither']}",
        "",
        f"**Health:** {health['no_model_output_or_failed']} without model output, "
        f"{health['missing']} missing, rate {health['rate']:.1%} (limit {health['limit']:.0%}). "
        f"Failure reasons: {health['failure_reasons']}. Gold query failures: {health['gold_failures'] or 'none'}",
        "",
        f"**Cost per question:** {report['cost']}",
    ]
    return "\n".join(out) + "\n"
