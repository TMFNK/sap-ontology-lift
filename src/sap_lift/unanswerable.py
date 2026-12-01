"""Schema-only probe for the unanswerable questions.

The Gym control arm always asks for a query, so it cannot show a refusal. This
probe sends the same schema dump and the same system prompt as the control arm,
plus one sentence that allows the model to say the data cannot answer. It is
reported apart from execution accuracy, and the prompt difference is stated
wherever the number appears.
"""

from __future__ import annotations

import json
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .score import REFUSAL_PROMPT

SYSTEM_PROMPT = (
    "Please reason step by step, and put your final answer within the tags "
    '"```sql" and "```".\n'
    "Return exactly the requested output fields and NO others."
)


def sqlite_schema_dump(db_path: Path) -> str:
    """Same text the harness puts into the control prompt."""
    with sqlite3.connect(str(db_path)) as conn:
        rows = conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL"
        ).fetchall()
    body = "\n".join(r[0].strip().rstrip(";") + ";" for r in rows)
    return f"BEGIN TRANSACTION;\n{body}\nCOMMIT;"


def build_messages(question: str, schema: str) -> list[dict[str, str]]:
    user = (
        f"### Question\n{question}\n\n"
        "Write a single sqlite query that answers the question. "
        f"{REFUSAL_PROMPT}\n\n"
        "The following is a SQL dump that describes the database and the tables in it.\n"
        f"{schema}"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def chat(endpoint: str, model: str, key: str, messages: list[dict[str, str]]) -> str:
    request = urllib.request.Request(
        f"{endpoint.rstrip('/')}/chat/completions",
        data=json.dumps({"model": model, "messages": messages, "max_tokens": 1500}).encode(),
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {key}"} if key else {}),
        },
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                body = json.loads(response.read())
            return body["choices"][0]["message"].get("content") or ""
        except urllib.error.HTTPError as error:
            if error.code == 429 and attempt < 2:
                time.sleep(20 * (attempt + 1))
                continue
            raise
    return ""


def run_floor(
    questions: list[dict[str, Any]],
    db_path: Path,
    endpoint: str,
    model: str,
    key: str = "",
    ask=chat,
) -> dict[str, str]:
    """Return the model's raw answer for each question, keyed by question_id."""
    schema = sqlite_schema_dump(db_path)
    return {
        q["question_id"]: ask(endpoint, model, key, build_messages(q["question"], schema))
        for q in questions
    }
