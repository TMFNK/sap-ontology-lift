import hashlib

from sap_lift.build import build, sqlite_path
from sap_lift.generate import (
    AS_OF,
    N_EQUIPMENT,
    N_PRODUCTION_ORDERS,
    N_PURCHASE_ORDERS,
    N_VENDORS,
    content_hash,
    generate_rows,
)


def _scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_row_counts(dbs):
    conn = dbs["tech"]
    assert _scalar(conn, "SELECT COUNT(*) FROM EQUI") == N_EQUIPMENT
    assert _scalar(conn, "SELECT COUNT(*) FROM LFA1") == N_VENDORS
    assert _scalar(conn, "SELECT COUNT(*) FROM EKKO") == N_PURCHASE_ORDERS
    assert _scalar(conn, "SELECT COUNT(*) FROM AFKO") == N_PRODUCTION_ORDERS
    assert _scalar(conn, "SELECT COUNT(*) FROM T001W") == 3
    assert _scalar(conn, "SELECT COUNT(*) FROM CRHD") == 24


def test_every_machine_day_adds_up_to_1440_minutes(dbs):
    conn = dbs["tech"]
    bad = _scalar(
        conn,
        "SELECT COUNT(*) FROM (SELECT EQUNR, DATUM FROM ZMDE GROUP BY EQUNR, DATUM "
        "HAVING SUM(DAUER) <> 1440)",
    )
    assert bad == 0
    states = {r[0] for r in conn.execute("SELECT DISTINCT ZSTAT FROM ZMDE")}
    assert states == {"R", "S", "I", "P", "U"}


def test_reference_integrity(dbs):
    conn = dbs["tech"]
    checks = {
        "CRHD plant": "SELECT COUNT(*) FROM CRHD WHERE WERKS NOT IN (SELECT WERKS FROM T001W)",
        "EQUI plant": "SELECT COUNT(*) FROM EQUI WHERE WERKS NOT IN (SELECT WERKS FROM T001W)",
        "EQUI work center": (
            "SELECT COUNT(*) FROM EQUI e WHERE e.ARBPL <> '' AND NOT EXISTS "
            "(SELECT 1 FROM CRHD w WHERE w.WERKS = e.WERKS AND w.ARBPL = e.ARBPL)"
        ),
        "ZMDE machine": "SELECT COUNT(*) FROM ZMDE WHERE EQUNR NOT IN (SELECT EQUNR FROM EQUI)",
        "AFIH machine": "SELECT COUNT(*) FROM AFIH WHERE EQUNR NOT IN (SELECT EQUNR FROM EQUI)",
        "RESB order": "SELECT COUNT(*) FROM RESB WHERE AUFNR NOT IN (SELECT AUFNR FROM AFIH)",
        "RESB material": "SELECT COUNT(*) FROM RESB WHERE MATNR NOT IN (SELECT MATNR FROM MARA)",
        "AFKO material": "SELECT COUNT(*) FROM AFKO WHERE MATNR NOT IN (SELECT MATNR FROM MARA)",
        "AFKO machine": "SELECT COUNT(*) FROM AFKO WHERE EQUNR NOT IN (SELECT EQUNR FROM EQUI)",
        "QMEL material": "SELECT COUNT(*) FROM QMEL WHERE MATNR NOT IN (SELECT MATNR FROM MARA)",
        "QMEL vendor": (
            "SELECT COUNT(*) FROM QMEL WHERE LIFNR <> '' AND LIFNR NOT IN (SELECT LIFNR FROM LFA1)"
        ),
        "QMEL production order": (
            "SELECT COUNT(*) FROM QMEL WHERE AUFNR <> '' AND AUFNR NOT IN (SELECT AUFNR FROM AFKO)"
        ),
        "MARC material": "SELECT COUNT(*) FROM MARC WHERE MATNR NOT IN (SELECT MATNR FROM MARA)",
        "MARD plant data": (
            "SELECT COUNT(*) FROM MARD d WHERE NOT EXISTS "
            "(SELECT 1 FROM MARC c WHERE c.MATNR = d.MATNR AND c.WERKS = d.WERKS)"
        ),
        "EKKO vendor": "SELECT COUNT(*) FROM EKKO WHERE LIFNR NOT IN (SELECT LIFNR FROM LFA1)",
        "EKPO order": "SELECT COUNT(*) FROM EKPO WHERE EBELN NOT IN (SELECT EBELN FROM EKKO)",
        "EKPO material": "SELECT COUNT(*) FROM EKPO WHERE MATNR NOT IN (SELECT MATNR FROM MARA)",
    }
    for name, sql in checks.items():
        assert _scalar(conn, sql) == 0, name


def test_flags_use_sap_style_blank_and_x(dbs):
    conn = dbs["tech"]
    for table, col, allowed in [
        ("EQUI", "LVORM", {"", "X"}),
        ("MARA", "LVORM", {"", "X"}),
        ("LFA1", "LOEVM", {"", "X"}),
        ("LFA1", "SPERM", {"", "X"}),
        ("EKPO", "LOEKZ", {"", "L"}),
        ("EKPO", "ELIKZ", {"", "X"}),
    ]:
        values = {r[0] for r in conn.execute(f"SELECT DISTINCT {col} FROM {table}")}
        assert values == allowed, (table, col, values)


def test_money_and_quantities_are_exact_in_binary_floating_point(dbs):
    conn = dbs["tech"]
    for table, col in [
        ("EKPO", "NETWR"),
        ("EKPO", "NETPR"),
        ("EKPO", "MENGE"),
        ("AFIH", "ARBEI"),
        ("AFIH", "AKOST"),
        ("AFKO", "GAMNG"),
        ("AFKO", "IASMG"),
        ("RESB", "ENMNG"),
        ("MARD", "LABST"),
    ]:
        bad = _scalar(
            conn, f"SELECT COUNT(*) FROM {table} WHERE ({col} * 4) != CAST({col} * 4 AS INTEGER)"
        )
        assert bad == 0, (table, col)


def test_business_traps_are_present(dbs):
    conn = dbs["tech"]
    # decommissioned but not flagged, and flagged but not decommissioned
    assert _scalar(conn, "SELECT COUNT(*) FROM EQUI WHERE AUSDT <> '' AND LVORM = ''") > 0
    assert _scalar(conn, "SELECT COUNT(*) FROM EQUI WHERE AUSDT = '' AND LVORM = 'X'") > 0
    assert _scalar(conn, "SELECT COUNT(*) FROM EQUI WHERE ARBPL = ''") == 6
    # open orders that are already overdue, and late production orders
    assert (
        _scalar(
            conn,
            "SELECT COUNT(*) FROM AFIH WHERE STTXT IN ('CRTD','REL') AND GLTRP < '"
            + AS_OF.isoformat()
            + "'",
        )
        > 0
    )
    assert _scalar(conn, "SELECT COUNT(*) FROM AFKO WHERE GETRI > GLTRP") > 0
    # purchase orders in more than one currency
    assert _scalar(conn, "SELECT COUNT(DISTINCT WAERS) FROM EKKO") == 3
    # spare parts below their reorder point exist
    assert (
        _scalar(
            conn,
            "SELECT COUNT(*) FROM (SELECT c.MATNR FROM MARC c LEFT JOIN MARD d "
            "ON d.MATNR = c.MATNR AND d.WERKS = c.WERKS WHERE c.DISMM = 'VB' "
            "GROUP BY c.MATNR, c.WERKS, c.MINBE HAVING COALESCE(SUM(d.LABST), 0) < c.MINBE)",
        )
        > 0
    )


def test_codes_can_be_decoded_from_the_data(dbs):
    """Each code has a text column next to it, so an ontology built from data can learn it."""
    conn = dbs["tech"]
    pairs = conn.execute("SELECT DISTINCT STGRU, STGTX FROM ZMDE WHERE STGRU <> ''").fetchall()
    codes = [p[0] for p in pairs]
    assert len(codes) == len(set(codes))
    assert ("E02", "Elektrikfehler") in pairs
    pairs = conn.execute("SELECT DISTINCT FECOD, QMTXT FROM QMEL").fetchall()
    assert len({p[0] for p in pairs}) == len(pairs) == 5
    texts = {r[0] for r in conn.execute("SELECT DISTINCT KTEXT FROM AFIH WHERE AUART = 'PM01'")}
    assert all(t.startswith("Störung") for t in texts)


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
    a = (tmp_path / "a" / "sap_plant_tech" / "evaluation.json").read_bytes()
    b = (tmp_path / "b" / "sap_plant_tech" / "evaluation.json").read_bytes()
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
