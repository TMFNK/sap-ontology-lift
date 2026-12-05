"""Table specs for the synthetic German factory database (SAP-style).

The database imitates what a German machine builder or manufacturer keeps in SAP ERP
(plant maintenance, production orders, quality notifications, materials, purchasing)
plus machine-state data from the shop floor (the kind of data a connectivity layer
collects). Names imitate SAP technical names (`EQUI`, `AFIH`, ...). They are not a real
SAP extract. Two naming variants describe the same rows:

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
        "T001W",
        "plants",
        "WERKS",
        ("WERKS", "plant", "TEXT"),
        ("NAME1", "plant_name", "TEXT"),
        ("ORT01", "city", "TEXT"),
        ("LAND1", "country", "TEXT"),
    ),
    _t(
        "CRHD",
        "work_centers",
        "WERKS,ARBPL",
        ("WERKS", "plant", "TEXT"),
        ("ARBPL", "work_center", "TEXT"),
        ("KTEXT", "description", "TEXT"),
        ("VERWE", "category", "TEXT"),
    ),
    _t(
        "EQUI",
        "equipment",
        "EQUNR",
        ("EQUNR", "equipment_id", "TEXT"),
        ("EQKTX", "description", "TEXT"),
        ("EQART", "equipment_type", "TEXT"),
        ("HERST", "manufacturer", "TEXT"),
        ("TYPBZ", "model", "TEXT"),
        ("BAUJJ", "construction_year", "TEXT"),
        ("INBDT", "commissioned_on", "TEXT"),
        ("AUSDT", "decommissioned_on", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("ARBPL", "work_center", "TEXT"),
        ("ABCKZ", "abc_indicator", "TEXT"),
        ("LVORM", "deletion_flag", "TEXT"),
    ),
    _t(
        "ZMDE",
        "machine_states",
        "EQUNR,DATUM,LFDNR",
        ("EQUNR", "equipment_id", "TEXT"),
        ("DATUM", "state_date", "TEXT"),
        ("LFDNR", "sequence", "INTEGER"),
        ("ZSTAT", "state", "TEXT"),
        ("STGRU", "reason_code", "TEXT"),
        ("STGTX", "reason_text", "TEXT"),
        ("DAUER", "duration_minutes", "INTEGER"),
    ),
    _t(
        "AFIH",
        "maintenance_orders",
        "AUFNR",
        ("AUFNR", "order_number", "TEXT"),
        ("EQUNR", "equipment_id", "TEXT"),
        ("AUART", "order_type", "TEXT"),
        ("KTEXT", "short_text", "TEXT"),
        ("PRIOK", "priority", "TEXT"),
        ("ERDAT", "created_on", "TEXT"),
        ("GSTRP", "basic_start", "TEXT"),
        ("GLTRP", "basic_finish", "TEXT"),
        ("IDAT2", "technically_completed_on", "TEXT"),
        ("STTXT", "status", "TEXT"),
        ("ARBEI", "actual_work_hours", "REAL"),
        ("AKOST", "actual_cost", "REAL"),
    ),
    _t(
        "RESB",
        "order_components",
        "AUFNR,RSPOS",
        ("AUFNR", "order_number", "TEXT"),
        ("RSPOS", "item_number", "TEXT"),
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("BDMNG", "required_quantity", "REAL"),
        ("ENMNG", "withdrawn_quantity", "REAL"),
    ),
    _t(
        "AFKO",
        "production_orders",
        "AUFNR",
        ("AUFNR", "order_number", "TEXT"),
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("ARBPL", "work_center", "TEXT"),
        ("EQUNR", "equipment_id", "TEXT"),
        ("GAMNG", "planned_quantity", "REAL"),
        ("WEMNG", "delivered_quantity", "REAL"),
        ("IASMG", "scrap_quantity", "REAL"),
        ("GMEIN", "unit", "TEXT"),
        ("GSTRP", "basic_start", "TEXT"),
        ("GLTRP", "basic_finish", "TEXT"),
        ("GETRI", "actual_finish", "TEXT"),
        ("STTXT", "status", "TEXT"),
    ),
    _t(
        "QMEL",
        "quality_notifications",
        "QMNUM",
        ("QMNUM", "notification_number", "TEXT"),
        ("QMART", "notification_type", "TEXT"),
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("LIFNR", "vendor_id", "TEXT"),
        ("AUFNR", "production_order", "TEXT"),
        ("QMDAT", "notification_date", "TEXT"),
        ("FECOD", "defect_code", "TEXT"),
        ("QMTXT", "defect_text", "TEXT"),
        ("ANZFE", "defect_count", "INTEGER"),
        ("QMDAB", "completed_on", "TEXT"),
    ),
    _t(
        "MARA",
        "materials",
        "MATNR",
        ("MATNR", "material", "TEXT"),
        ("MAKTX", "description", "TEXT"),
        ("MTART", "material_type", "TEXT"),
        ("MATKL", "material_group", "TEXT"),
        ("MEINS", "base_unit", "TEXT"),
        ("ERSDA", "created_on", "TEXT"),
        ("LVORM", "deletion_flag", "TEXT"),
    ),
    _t(
        "MARC",
        "material_plant_data",
        "MATNR,WERKS",
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("MINBE", "reorder_point", "REAL"),
        ("EISBE", "safety_stock", "REAL"),
        ("PLIFZ", "planned_delivery_days", "INTEGER"),
        ("DISMM", "planning_type", "TEXT"),
        ("BESKZ", "procurement_type", "TEXT"),
    ),
    _t(
        "MARD",
        "stock_by_location",
        "MATNR,WERKS,LGORT",
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("LGORT", "storage_location", "TEXT"),
        ("LABST", "unrestricted_stock", "REAL"),
        ("SPEME", "blocked_stock", "REAL"),
        ("INSME", "quality_inspection_stock", "REAL"),
    ),
    _t(
        "LFA1",
        "vendors",
        "LIFNR",
        ("LIFNR", "vendor_id", "TEXT"),
        ("NAME1", "name", "TEXT"),
        ("ORT01", "city", "TEXT"),
        ("LAND1", "country", "TEXT"),
        ("KTOKK", "account_group", "TEXT"),
        ("SPERM", "purchasing_block", "TEXT"),
        ("LOEVM", "deletion_flag", "TEXT"),
        ("ERDAT", "created_on", "TEXT"),
    ),
    _t(
        "EKKO",
        "purchase_orders",
        "EBELN",
        ("EBELN", "po_number", "TEXT"),
        ("LIFNR", "vendor_id", "TEXT"),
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
        ("MATNR", "material", "TEXT"),
        ("WERKS", "plant", "TEXT"),
        ("MENGE", "quantity", "REAL"),
        ("MEINS", "unit", "TEXT"),
        ("NETPR", "net_price", "REAL"),
        ("NETWR", "net_value", "REAL"),
        ("EINDT", "promised_delivery_date", "TEXT"),
        ("WEDAT", "goods_receipt_date", "TEXT"),
        ("LOEKZ", "deletion_indicator", "TEXT"),
        ("ELIKZ", "delivery_completed", "TEXT"),
    ),
)

TABLES_BY_TECH: dict[str, Table] = {t.tech: t for t in TABLES}

# Optional foreign keys, only emitted with declare_fks=True: (table, column, ref table, ref column).
FOREIGN_KEYS: tuple[tuple[str, str, str, str], ...] = (
    ("CRHD", "WERKS", "T001W", "WERKS"),
    ("EQUI", "WERKS", "T001W", "WERKS"),
    ("ZMDE", "EQUNR", "EQUI", "EQUNR"),
    ("AFIH", "EQUNR", "EQUI", "EQUNR"),
    ("RESB", "AUFNR", "AFIH", "AUFNR"),
    ("RESB", "MATNR", "MARA", "MATNR"),
    ("AFKO", "MATNR", "MARA", "MATNR"),
    ("AFKO", "WERKS", "T001W", "WERKS"),
    ("QMEL", "MATNR", "MARA", "MATNR"),
    ("QMEL", "WERKS", "T001W", "WERKS"),
    ("MARC", "MATNR", "MARA", "MATNR"),
    ("MARC", "WERKS", "T001W", "WERKS"),
    ("MARD", "MATNR", "MARA", "MATNR"),
    ("EKKO", "LIFNR", "LFA1", "LIFNR"),
    ("EKPO", "EBELN", "EKKO", "EBELN"),
    ("EKPO", "MATNR", "MARA", "MATNR"),
    ("EKPO", "WERKS", "T001W", "WERKS"),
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
