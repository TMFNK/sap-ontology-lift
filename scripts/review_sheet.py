#!/usr/bin/env python3
"""Write a review sheet of every question, its gold SQL and what that SQL returns.

    uv run python scripts/review_sheet.py > review-sheet.md

For the second pass the plan asks for before the test split is frozen: read each
question, read the SQL, look at the first rows, and say whether the SQL answers
the question the way a plant person (maintenance, production, quality, purchasing) would mean it.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

from sap_lift.build import sqlite_path
from sap_lift.questions import QUESTIONS, assign_splits, render_sql

DATASETS = Path(__file__).resolve().parents[1] / "datasets"
CASE_ORDER = ("plain", "cryptic", "definition", "multihop", "unanswerable")


def fmt_rows(conn: sqlite3.Connection, sql: str, limit: int = 3) -> tuple[int, str]:
    rows = conn.execute(sql).fetchall()
    shown = "; ".join(str(tuple(r)) for r in rows[:limit])
    return len(rows), shown[:240] + (" ..." if len(shown) > 240 else "")


def main() -> None:
    splits = assign_splits()
    conn = sqlite3.connect(str(sqlite_path(DATASETS, "tech")))
    out = sys.stdout
    answerable = [q for q in QUESTIONS if q.sql]
    out.write(
        f"{len(answerable)} answerable base questions and "
        f"{len(QUESTIONS) - len(answerable)} unanswerable. "
        "SQL shown is the technical-name variant; the readable-name variant is the same query "
        "with other names (a test checks both return the same rows).\n\n"
    )
    for case in CASE_ORDER:
        group = [q for q in QUESTIONS if q.case == case]
        out.write(f"## {case} ({len(group)})\n\n")
        for q in group:
            out.write(f"### {q.ref} - {case} - {splits[q.ref]} - {q.persona}\n\n")
            out.write(f"- **English:** {q.en}\n")
            out.write(f"- **German:** {q.de or '(none)'}\n")
            if q.sql:
                sql = render_sql(q.sql, "tech")
                count, shown = fmt_rows(conn, sql)
                out.write(f"- **Gold SQL:** `{' '.join(sql.split())}`\n")
                out.write(f"- **Returns:** {count} row(s). First: {shown}\n")
            else:
                out.write(
                    "- **Gold SQL:** none. Correct behavior: say the data cannot answer this.\n"
                )
            out.write("- **Review:** [ ] correct  [ ] wrong SQL  [ ] unclear question  Note: \n\n")


if __name__ == "__main__":
    main()
