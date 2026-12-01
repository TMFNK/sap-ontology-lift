import hashlib

from sap_lift.build import build, sqlite_path
from sap_lift.generate import N_INVOICES, N_VENDORS, content_hash, generate_rows


def _scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_row_counts(dbs):
    conn = dbs["tech"]
    assert _scalar(conn, "SELECT COUNT(*) FROM LFA1") == N_VENDORS
    assert _scalar(conn, "SELECT COUNT(*) FROM RBKP") == N_INVOICES
    assert _scalar(conn, "SELECT COUNT(*) FROM T001") == 3
    assert _scalar(conn, "SELECT COUNT(*) FROM EKKO") == 2000


def test_every_invoice_is_exactly_one_open_or_cleared_item(dbs):
    conn = dbs["tech"]
    open_n = _scalar(conn, "SELECT COUNT(*) FROM BSIK")
    cleared_n = _scalar(conn, "SELECT COUNT(*) FROM BSAK")
    assert open_n + cleared_n == N_INVOICES
    assert 1000 <= open_n <= 1800
    both = _scalar(
        conn,
        "SELECT COUNT(*) FROM BSIK o JOIN BSAK c ON c.BELNR = o.BELNR AND c.GJAHR = o.GJAHR",
    )
    assert both == 0


def test_reference_integrity(dbs):
    conn = dbs["tech"]
    checks = {
        "LFB1 vendor": "SELECT COUNT(*) FROM LFB1 WHERE LIFNR NOT IN (SELECT LIFNR FROM LFA1)",
        "LFB1 company": "SELECT COUNT(*) FROM LFB1 WHERE BUKRS NOT IN (SELECT BUKRS FROM T001)",
        "LFBK vendor": "SELECT COUNT(*) FROM LFBK WHERE LIFNR NOT IN (SELECT LIFNR FROM LFA1)",
        "EKKO vendor-company": (
            "SELECT COUNT(*) FROM EKKO o WHERE NOT EXISTS "
            "(SELECT 1 FROM LFB1 v WHERE v.LIFNR = o.LIFNR AND v.BUKRS = o.BUKRS)"
        ),
        "EKKO group": "SELECT COUNT(*) FROM EKKO WHERE EKGRP NOT IN (SELECT EKGRP FROM T024)",
        "EKPO order": "SELECT COUNT(*) FROM EKPO WHERE EBELN NOT IN (SELECT EBELN FROM EKKO)",
        "RBKP order": "SELECT COUNT(*) FROM RBKP WHERE EBELN NOT IN (SELECT EBELN FROM EKKO)",
        "BSIK invoice": (
            "SELECT COUNT(*) FROM BSIK o WHERE NOT EXISTS (SELECT 1 FROM RBKP i "
            "WHERE i.BELNR = o.BELNR AND i.GJAHR = o.GJAHR AND i.BUKRS = o.BUKRS)"
        ),
        "BSAK invoice": (
            "SELECT COUNT(*) FROM BSAK o WHERE NOT EXISTS (SELECT 1 FROM RBKP i "
            "WHERE i.BELNR = o.BELNR AND i.GJAHR = o.GJAHR AND i.BUKRS = o.BUKRS)"
        ),
    }
    for name, sql in checks.items():
        assert _scalar(conn, sql) == 0, name


def test_flags_use_sap_style_blank_and_x(dbs):
    conn = dbs["tech"]
    for table, col in [
        ("LFA1", "SPERR"),
        ("LFA1", "SPERM"),
        ("LFA1", "LOEVM"),
        ("LFB1", "ZAHLS"),
        ("EKPO", "LOEKZ"),
        ("EKPO", "ELIKZ"),
    ]:
        values = {r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM {table}")}
        assert values <= {"", "X", "A", "L"}, (table, col, values)
        assert "" in values and len(values) >= 2
        assert None not in values


def test_money_is_exact_in_binary_floating_point(dbs):
    conn = dbs["tech"]
    for table, col in [
        ("EKPO", "NETWR"),
        ("EKPO", "NETPR"),
        ("RBKP", "RMWWR"),
        ("BSIK", "DMBTR"),
        ("BSAK", "DMBTR"),
    ]:
        bad = _scalar(
            conn, f"SELECT COUNT(*) FROM {table} WHERE ({col} * 4) != CAST({col} * 4 AS INTEGER)"
        )
        assert bad == 0, (table, col)


def test_business_traps_are_present(dbs):
    conn = dbs["tech"]
    assert _scalar(conn, "SELECT COUNT(*) FROM EKPO WHERE LOEKZ = 'L'") > 0
    assert _scalar(conn, "SELECT COUNT(*) FROM LFA1 WHERE STCEG = ''") > 0
    foreign_docs = _scalar(
        conn,
        "SELECT COUNT(*) FROM BSIK o JOIN T001 c ON c.BUKRS = o.BUKRS WHERE o.WAERS <> c.WAERS",
    )
    assert foreign_docs > 0
    assert (
        _scalar(
            conn,
            "SELECT COUNT(DISTINCT v.LIFNR) FROM LFA1 v JOIN LFBK b ON b.LIFNR = v.LIFNR WHERE b.BANKS <> v.LAND1",
        )
        > 0
    )


def test_same_seed_same_rows_and_hashes(tmp_path):
    assert generate_rows(7) == generate_rows(7)
    assert generate_rows(7) != generate_rows(8)
    m1 = build(tmp_path / "a", seed=7)
    m2 = build(tmp_path / "b", seed=7)
    assert m1 == m2
    for variant in ("tech", "friendly"):
        assert content_hash(sqlite_path(tmp_path / "a", variant)) == content_hash(
            sqlite_path(tmp_path / "b", variant)
        )
    a = (tmp_path / "a" / "sap_p2p_tech" / "evaluation.json").read_bytes()
    b = (tmp_path / "b" / "sap_p2p_tech" / "evaluation.json").read_bytes()
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
