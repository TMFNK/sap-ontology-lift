"""Table specs for the synthetic procure-to-pay database.

The names imitate SAP technical names (`LFA1`, `EKKO`, ...). They are not a real SAP
extract. Two naming variants describe the same rows:

* ``tech``     SAP technical names, the case where a meaning layer should help
* ``friendly`` readable names, to isolate what the ontology adds beyond naming

The DDL has primary keys but no foreign keys and no comments, on purpose: real SAP
databases do not declare foreign keys, and any comment would leak meaning into the
schema-only control arm. ``declare_fks=True`` adds them for a later ablation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Variant = Literal["tech", "friendly"]
VARIANTS: tuple[Variant, ...] = ("tech", "friendly")


@dataclass(frozen=True)
class Column:
    tech: str
    friendly: str
    sqltype: str


@dataclass(frozen=True)
class Table:
    tech: str
    friendly: str
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...]

    def column(self, tech: str) -> Column:
        for col in self.columns:
            if col.tech == tech:
                return col
        raise KeyError(f"{self.tech} has no column {tech}")


def _t(tech: str, friendly: str, pk: str, *cols: tuple[str, str, str]) -> Table:
    return Table(
        tech=tech,
        friendly=friendly,
        columns=tuple(Column(*c) for c in cols),
        primary_key=tuple(pk.split(",")),
    )


TABLES: tuple[Table, ...] = (
    _t(
        "T001",
        "company_codes",
        "BUKRS",
        ("BUKRS", "company_code", "TEXT"),
        ("BUTXT", "company_name", "TEXT"),
        ("WAERS", "currency", "TEXT"),
    ),
    _t(
        "T024",
        "purchasing_groups",
        "EKGRP",
        ("EKGRP", "purchasing_group", "TEXT"),
        ("EKNAM", "purchasing_group_name", "TEXT"),
    ),
    _t(
        "LFA1",
        "vendors",
        "LIFNR",
        ("LIFNR", "vendor_id", "TEXT"),
        ("NAME1", "name", "TEXT"),
        ("ORT01", "city", "TEXT"),
        ("PSTLZ", "postal_code", "TEXT"),
        ("LAND1", "country", "TEXT"),
        ("STCEG", "vat_id", "TEXT"),
        ("KTOKK", "account_group", "TEXT"),
        ("SPERR", "posting_block", "TEXT"),
        ("SPERM", "purchasing_block", "TEXT"),
        ("LOEVM", "deletion_flag", "TEXT"),
        ("ERDAT", "created_on", "TEXT"),
    ),
    _t(
        "LFB1",
        "vendor_company_data",
        "LIFNR,BUKRS",
        ("LIFNR", "vendor_id", "TEXT"),
        ("BUKRS", "company_code", "TEXT"),
        ("ZTERM", "payment_terms", "TEXT"),
        ("AKONT", "reconciliation_account", "TEXT"),
        ("SPERR", "company_posting_block", "TEXT"),
        ("ZAHLS", "payment_block", "TEXT"),
        ("LOEVM", "company_deletion_flag", "TEXT"),
    ),
    _t(
        "LFBK",
        "vendor_bank_accounts",
        "LIFNR,BANKN",
        ("LIFNR", "vendor_id", "TEXT"),
        ("BANKS", "bank_country", "TEXT"),
        ("BANKL", "bank_key", "TEXT"),
        ("BANKN", "account_number", "TEXT"),
    ),
    _t(
        "EKKO",
        "purchase_orders",
        "EBELN",
        ("EBELN", "po_number", "TEXT"),
        ("LIFNR", "vendor_id", "TEXT"),
        ("BUKRS", "company_code", "TEXT"),
        ("BSART", "document_type", "TEXT"),
        ("BEDAT", "order_date", "TEXT"),
        ("EKGRP", "purchasing_group", "TEXT"),
        ("WAERS", "currency", "TEXT"),
    ),
    _t(
        "EKPO",
        "purchase_order_items",
        "EBELN,EBELP",
        ("EBELN", "po_number", "TEXT"),
        ("EBELP", "item_number", "TEXT"),
        ("TXZ01", "short_text", "TEXT"),
        ("MENGE", "quantity", "REAL"),
        ("MEINS", "unit", "TEXT"),
        ("NETPR", "net_price", "REAL"),
        ("NETWR", "net_value", "REAL"),
        ("LOEKZ", "deletion_indicator", "TEXT"),
        ("ELIKZ", "delivery_completed", "TEXT"),
    ),
    _t(
        "RBKP",
        "invoices",
        "BELNR,GJAHR",
        ("BELNR", "invoice_number", "TEXT"),
        ("GJAHR", "fiscal_year", "TEXT"),
        ("LIFNR", "vendor_id", "TEXT"),
        ("BUKRS", "company_code", "TEXT"),
        ("EBELN", "po_number", "TEXT"),
        ("BLDAT", "document_date", "TEXT"),
        ("BUDAT", "posting_date", "TEXT"),
        ("RMWWR", "gross_amount", "REAL"),
        ("WAERS", "currency", "TEXT"),
        ("ZLSPR", "payment_block", "TEXT"),
    ),
    _t(
        "BSIK",
        "open_vendor_items",
        "BELNR,GJAHR,BUKRS",
        ("LIFNR", "vendor_id", "TEXT"),
        ("BUKRS", "company_code", "TEXT"),
        ("BELNR", "invoice_number", "TEXT"),
        ("GJAHR", "fiscal_year", "TEXT"),
        ("BUDAT", "posting_date", "TEXT"),
        ("ZFBDT", "baseline_date", "TEXT"),
        ("DMBTR", "amount_local_currency", "REAL"),
        ("WRBTR", "amount_document_currency", "REAL"),
        ("WAERS", "document_currency", "TEXT"),
    ),
    _t(
        "BSAK",
        "cleared_vendor_items",
        "BELNR,GJAHR,BUKRS",
        ("LIFNR", "vendor_id", "TEXT"),
        ("BUKRS", "company_code", "TEXT"),
        ("BELNR", "invoice_number", "TEXT"),
        ("GJAHR", "fiscal_year", "TEXT"),
        ("BUDAT", "posting_date", "TEXT"),
        ("ZFBDT", "baseline_date", "TEXT"),
        ("AUGDT", "clearing_date", "TEXT"),
        ("DMBTR", "amount_local_currency", "REAL"),
        ("WRBTR", "amount_document_currency", "REAL"),
        ("WAERS", "document_currency", "TEXT"),
    ),
)

TABLES_BY_TECH: dict[str, Table] = {t.tech: t for t in TABLES}

# Optional foreign keys, only emitted with declare_fks=True: (table, column(s), ref table, ref column(s)).
FOREIGN_KEYS: tuple[tuple[str, str, str, str], ...] = (
    ("LFB1", "LIFNR", "LFA1", "LIFNR"),
    ("LFB1", "BUKRS", "T001", "BUKRS"),
    ("LFBK", "LIFNR", "LFA1", "LIFNR"),
    ("EKKO", "LIFNR", "LFA1", "LIFNR"),
    ("EKKO", "BUKRS", "T001", "BUKRS"),
    ("EKKO", "EKGRP", "T024", "EKGRP"),
    ("EKPO", "EBELN", "EKKO", "EBELN"),
    ("RBKP", "LIFNR", "LFA1", "LIFNR"),
    ("RBKP", "EBELN", "EKKO", "EBELN"),
    ("BSIK", "LIFNR", "LFA1", "LIFNR"),
    ("BSAK", "LIFNR", "LFA1", "LIFNR"),
)


def table_name(tech: str, variant: Variant) -> str:
    table = TABLES_BY_TECH[tech]
    return table.tech if variant == "tech" else table.friendly


def column_name(table: str, tech_col: str, variant: Variant) -> str:
    col = TABLES_BY_TECH[table].column(tech_col)
    return col.tech if variant == "tech" else col.friendly


def create_table_sql(table: Table, variant: Variant, declare_fks: bool = False) -> str:
    cols = [f"  {column_name(table.tech, c.tech, variant)} {c.sqltype}" for c in table.columns]
    pk = ", ".join(column_name(table.tech, c, variant) for c in table.primary_key)
    cols.append(f"  PRIMARY KEY ({pk})")
    if declare_fks:
        for tbl, col, ref_tbl, ref_col in FOREIGN_KEYS:
            if tbl == table.tech:
                cols.append(
                    f"  FOREIGN KEY ({column_name(tbl, col, variant)}) REFERENCES "
                    f"{table_name(ref_tbl, variant)} ({column_name(ref_tbl, ref_col, variant)})"
                )
    return f"CREATE TABLE {table_name(table.tech, variant)} (\n" + ",\n".join(cols) + "\n)"
