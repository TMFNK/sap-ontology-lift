import collections
import re

from sap_lift.questions import CASES, DEV_PER_CASE, QUESTIONS, assign_splits, render_sql


def _rows(conn, sql):
    return sorted(
        (
            tuple(round(v, 6) if isinstance(v, float) else v for v in row)
            for row in conn.execute(sql)
        ),
        key=repr,
    )


def test_refs_are_unique_and_cases_known():
    refs = [q.ref for q in QUESTIONS]
    assert len(refs) == len(set(refs))
    assert {q.case for q in QUESTIONS} == set(CASES)


def test_case_counts_match_the_plan():
    counts = collections.Counter(q.case for q in QUESTIONS)
    assert counts == {
        "plain": 15,
        "cryptic": 25,
        "definition": 20,
        "multihop": 15,
        "unanswerable": 10,
    }
    assert sum(1 for q in QUESTIONS if q.de) == 30
    assert sum(1 for q in QUESTIONS if q.de and q.sql is None) == 5


def test_no_unresolved_placeholders():
    for q in QUESTIONS:
        if q.sql is None:
            continue
        for variant in ("tech", "friendly"):
            assert not re.search(r"[{}]", render_sql(q.sql, variant)), (q.ref, variant)


def test_gold_sql_runs_and_returns_rows_in_both_variants(dbs):
    for q in QUESTIONS:
        if q.sql is None:
            continue
        for variant, conn in dbs.items():
            rows = conn.execute(render_sql(q.sql, variant)).fetchall()
            assert rows, f"{q.ref} returned no rows on {variant}"


def test_variants_return_the_same_results(dbs):
    for q in QUESTIONS:
        if q.sql is None:
            continue
        tech = _rows(dbs["tech"], render_sql(q.sql, "tech"))
        friendly = _rows(dbs["friendly"], render_sql(q.sql, "friendly"))
        assert tech == friendly, q.ref


def test_gold_sql_does_not_trivially_collapse(dbs):
    """A count that equals the whole table, or a total of zero, would make a weak question."""
    conn = dbs["tech"]
    total_vendors = conn.execute("SELECT COUNT(*) FROM LFA1").fetchone()[0]
    for ref in ("d01", "d02", "d03", "d05", "d16", "d20", "c23"):
        q = next(x for x in QUESTIONS if x.ref == ref)
        value = conn.execute(render_sql(q.sql, "tech")).fetchone()[0]
        assert 0 < value < total_vendors, ref


def test_definition_traps_give_different_answers_than_the_naive_column(dbs):
    conn = dbs["tech"]

    def gold(ref):
        q = next(x for x in QUESTIONS if x.ref == ref)
        return conn.execute(render_sql(q.sql, "tech")).fetchone()[0]

    naive_blocked = conn.execute("SELECT COUNT(*) FROM LFA1 WHERE SPERR = 'X'").fetchone()[0]
    assert gold("d01") != naive_blocked
    assert gold("d02") != naive_blocked
    assert gold("d07") < conn.execute("SELECT COUNT(*) FROM BSIK").fetchone()[0]
    assert gold("d09") != conn.execute("SELECT COUNT(*) FROM EKPO WHERE ELIKZ = ''").fetchone()[0]
    assert gold("d03") + gold("d05") == conn.execute("SELECT COUNT(*) FROM LFA1").fetchone()[0]


def test_split_sizes_and_stratification():
    splits = assign_splits(42)
    assert len(splits) == 85
    dev = [r for r, s in splits.items() if s == "dev"]
    test = [r for r, s in splits.items() if s == "test"]
    assert len(dev) == 30 and len(test) == 55
    case_of = {q.ref: q.case for q in QUESTIONS}
    for case in CASES:
        assert sum(1 for r in dev if case_of[r] == case) == DEV_PER_CASE[case]
    assert not set(dev) & set(test)
    assert assign_splits(42) == splits
    assert assign_splits(43) != splits


def test_unanswerable_questions_have_no_sql():
    assert all(q.sql is None for q in QUESTIONS if q.case == "unanswerable")
    assert all(q.sql is not None for q in QUESTIONS if q.case != "unanswerable")
