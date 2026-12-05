import sqlite3

from sap_lift.generate import generate_rows, write_sqlite
from sap_lift.schema import TABLES, VARIANTS, create_table_sql, table_name


def test_default_ddl_has_primary_keys_but_no_foreign_keys_or_comments():
    for variant in VARIANTS:
        for table in TABLES:
            sql = create_table_sql(table, variant)
            assert "PRIMARY KEY" in sql
            assert "FOREIGN KEY" not in sql
            assert "--" not in sql and "/*" not in sql


def test_declare_fks_adds_foreign_keys():
    sql = "\n".join(create_table_sql(t, "tech", declare_fks=True) for t in TABLES)
    assert "FOREIGN KEY (EQUNR) REFERENCES EQUI (EQUNR)" in sql
    assert "FOREIGN KEY (WERKS) REFERENCES T001W (WERKS)" in sql


def test_variants_describe_the_same_tables_with_different_names():
    assert len(TABLES) == 14
    for table in TABLES:
        assert table_name(table.tech, "tech") == table.tech
        assert table_name(table.tech, "friendly") != table.tech
        assert len({c.friendly for c in table.columns}) == len(table.columns)


def test_friendly_variant_has_no_sap_technical_names(tmp_path):
    rows = generate_rows(1)
    path = tmp_path / "f.sqlite"
    write_sqlite(rows, path, "friendly")
    conn = sqlite3.connect(str(path))
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert names == {t.friendly for t in TABLES}
    conn.close()
