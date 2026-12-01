"""Question set: English base questions, German paraphrases, unanswerable questions.

Gold SQL is written once in SAP technical names with placeholders and rendered per
naming variant, so the two variants are equivalent by construction:

    {LFA1}          -> table name
    {LFA1.NAME1}    -> column name (unqualified; the template writes the alias)

Case types
    plain         one table, one condition, no business rule
    cryptic       needs coded tables or columns interpreted (BSIK, ZTERM, MEINS, ...)
    definition    needs a business rule that is not a column (blocked, active, overdue, ...)
    multihop      3 to 5 tables
    unanswerable  the data cannot answer it; correct behavior is to say so

Business rules used by the `definition` questions (written down here so the gold SQL is
auditable):
    blocked for payment   any company-code record of the vendor has ZAHLS <> ''
    blocked for posting   LFA1.SPERR = 'X' or any LFB1.SPERR = 'X'
    active vendor         LFA1.LOEVM, LFA1.SPERR and LFA1.SPERM are all ''
    inactive vendor       not active
    overdue open item     baseline date + payment-term days < 2026-11-30
    invoice block         RBKP.ZLSPR = 'R' verification block, 'A' payment block
    valid order item      EKPO.LOEKZ = ''
    open for delivery     EKPO.ELIKZ = '' and EKPO.LOEKZ = ''
    dormant vendor        active vendor with no invoice posted in 2026
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from .schema import Variant, column_name, table_name

_PLACEHOLDER = re.compile(r"\{([A-Z0-9]+)(?:\.([A-Z0-9]+))?\}")


def render_sql(template: str, variant: Variant) -> str:
    def sub(m: re.Match[str]) -> str:
        table, col = m.group(1), m.group(2)
        return table_name(table, variant) if col is None else column_name(table, col, variant)

    return _PLACEHOLDER.sub(sub, template)


@dataclass(frozen=True)
class Q:
    ref: str
    case: str
    en: str
    sql: str | None
    de: str = ""


def _days(ref: str) -> str:
    return (
        f"CASE {ref} WHEN 'Z000' THEN 0 WHEN 'Z014' THEN 14 "
        "WHEN 'Z030' THEN 30 WHEN 'Z060' THEN 60 END"
    )


def _due(baseline: str, terms: str) -> str:
    return f"date({baseline}, '+' || ({_days(terms)}) || ' days')"


ACTIVE = "v.{LFA1.LOEVM} = '' AND v.{LFA1.SPERR} = '' AND v.{LFA1.SPERM} = ''"
JOIN_OI_TERMS = (
    "FROM {BSIK} oi JOIN {LFB1} vc ON vc.{LFB1.LIFNR} = oi.{BSIK.LIFNR} "
    "AND vc.{LFB1.BUKRS} = oi.{BSIK.BUKRS}"
)
OI_DUE = _due("oi.{BSIK.ZFBDT}", "vc.{LFB1.ZTERM}")
CI_DUE = _due("ci.{BSAK.ZFBDT}", "vc.{LFB1.ZTERM}")
BLOCKED_PAY_VENDORS = "(SELECT {LFB1.LIFNR} FROM {LFB1} WHERE {LFB1.ZAHLS} <> '')"

QUESTIONS: tuple[Q, ...] = (
    # ------------------------------------------------------------------ plain
    Q("p01", "plain", "How many vendors are in the database?", "SELECT COUNT(*) FROM {LFA1}"),
    Q(
        "p02",
        "plain",
        "How many vendors are located in Germany?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.LAND1} = 'DE'",
        "Wie viele Lieferanten sitzen in Deutschland?",
    ),
    Q(
        "p03",
        "plain",
        "List the names of all vendors in Munich.",
        "SELECT v.{LFA1.NAME1} FROM {LFA1} v WHERE v.{LFA1.ORT01} = 'München'",
        "Nenne die Namen aller Lieferanten in München.",
    ),
    Q(
        "p04",
        "plain",
        "How many purchase orders were created in 2026?",
        "SELECT COUNT(*) FROM {EKKO} o WHERE o.{EKKO.BEDAT} >= '2026-01-01' "
        "AND o.{EKKO.BEDAT} < '2027-01-01'",
    ),
    Q("p05", "plain", "How many order items are there in total?", "SELECT COUNT(*) FROM {EKPO}"),
    Q(
        "p06",
        "plain",
        "How many invoices were posted in March 2026?",
        "SELECT COUNT(*) FROM {RBKP} i WHERE i.{RBKP.BUDAT} >= '2026-03-01' "
        "AND i.{RBKP.BUDAT} < '2026-04-01'",
    ),
    Q(
        "p07",
        "plain",
        "Show the number of vendors per country.",
        "SELECT v.{LFA1.LAND1}, COUNT(*) FROM {LFA1} v GROUP BY v.{LFA1.LAND1}",
    ),
    Q(
        "p08",
        "plain",
        "Which company codes exist and what are their names?",
        "SELECT c.{T001.BUKRS}, c.{T001.BUTXT} FROM {T001} c",
    ),
    Q(
        "p09",
        "plain",
        "How many vendors have no VAT ID?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.STCEG} = ''",
        "Wie viele Lieferanten haben keine USt-IdNr?",
    ),
    Q(
        "p10",
        "plain",
        "What is the earliest order date in the database?",
        "SELECT MIN(o.{EKKO.BEDAT}) FROM {EKKO} o",
    ),
    Q(
        "p11",
        "plain",
        "How many bank accounts are stored for vendors?",
        "SELECT COUNT(*) FROM {LFBK}",
    ),
    Q(
        "p12",
        "plain",
        "List all purchasing groups with their names.",
        "SELECT g.{T024.EKGRP}, g.{T024.EKNAM} FROM {T024} g",
    ),
    Q(
        "p13",
        "plain",
        "How many purchase orders are there per document type?",
        "SELECT o.{EKKO.BSART}, COUNT(*) FROM {EKKO} o GROUP BY o.{EKKO.BSART}",
        "Wie viele Bestellungen gibt es pro Belegart?",
    ),
    Q(
        "p14",
        "plain",
        "What is the latest invoice posting date?",
        "SELECT MAX(i.{RBKP.BUDAT}) FROM {RBKP} i",
    ),
    Q(
        "p15",
        "plain",
        "How many vendors were created in 2025?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.ERDAT} >= '2025-01-01' "
        "AND v.{LFA1.ERDAT} < '2026-01-01'",
    ),
    # ---------------------------------------------------------------- cryptic
    Q(
        "c01",
        "cryptic",
        "How many open vendor items are there?",
        "SELECT COUNT(*) FROM {BSIK}",
        "Wie viele offene Lieferantenposten gibt es?",
    ),
    Q("c02", "cryptic", "How many cleared vendor items are there?", "SELECT COUNT(*) FROM {BSAK}"),
    Q(
        "c03",
        "cryptic",
        "What is the total open amount in local currency per company code?",
        "SELECT oi.{BSIK.BUKRS}, SUM(oi.{BSIK.DMBTR}) FROM {BSIK} oi GROUP BY oi.{BSIK.BUKRS}",
        "Wie hoch ist der offene Betrag in Hauswährung je Buchungskreis?",
    ),
    Q(
        "c04",
        "cryptic",
        "How many vendor-company assignments exist for each payment term?",
        "SELECT vc.{LFB1.ZTERM}, COUNT(*) FROM {LFB1} vc GROUP BY vc.{LFB1.ZTERM}",
    ),
    Q(
        "c05",
        "cryptic",
        "How many vendors belong to the account group KRED?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.KTOKK} = 'KRED'",
    ),
    Q(
        "c06",
        "cryptic",
        "What is the total net order value per purchasing group name and currency?",
        "SELECT g.{T024.EKNAM}, o.{EKKO.WAERS}, SUM(it.{EKPO.NETWR}) FROM {EKPO} it "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = it.{EKPO.EBELN} "
        "JOIN {T024} g ON g.{T024.EKGRP} = o.{EKKO.EKGRP} "
        "GROUP BY g.{T024.EKNAM}, o.{EKKO.WAERS}",
        "Wie hoch ist der Netto-Bestellwert je Einkäufergruppe (Name) und Währung?",
    ),
    Q(
        "c07",
        "cryptic",
        "How many order items are measured in kilograms?",
        "SELECT COUNT(*) FROM {EKPO} it WHERE it.{EKPO.MEINS} = 'KG'",
    ),
    Q(
        "c08",
        "cryptic",
        "Which vendors have more than one bank account? Show the vendor number and the count.",
        "SELECT b.{LFBK.LIFNR}, COUNT(*) FROM {LFBK} b GROUP BY b.{LFBK.LIFNR} HAVING COUNT(*) > 1",
        "Welche Lieferanten haben mehr als ein Bankkonto? Zeige Lieferantennummer und Anzahl.",
    ),
    Q(
        "c09",
        "cryptic",
        "What is the average gross invoice amount per currency?",
        "SELECT i.{RBKP.WAERS}, AVG(i.{RBKP.RMWWR}) FROM {RBKP} i GROUP BY i.{RBKP.WAERS}",
    ),
    Q(
        "c10",
        "cryptic",
        "How many invoices exist per fiscal year?",
        "SELECT i.{RBKP.GJAHR}, COUNT(*) FROM {RBKP} i GROUP BY i.{RBKP.GJAHR}",
    ),
    Q(
        "c11",
        "cryptic",
        "How many order items are marked as fully delivered?",
        "SELECT COUNT(*) FROM {EKPO} it WHERE it.{EKPO.ELIKZ} = 'X'",
    ),
    Q(
        "c12",
        "cryptic",
        "For company code 1000, how many vendors use each reconciliation account?",
        "SELECT vc.{LFB1.AKONT}, COUNT(*) FROM {LFB1} vc WHERE vc.{LFB1.BUKRS} = '1000' "
        "GROUP BY vc.{LFB1.AKONT}",
        "Wie viele Lieferanten nutzen im Buchungskreis 1000 jedes Abstimmkonto?",
    ),
    Q(
        "c13",
        "cryptic",
        "What is the total open amount in document currency per currency?",
        "SELECT oi.{BSIK.WAERS}, SUM(oi.{BSIK.WRBTR}) FROM {BSIK} oi GROUP BY oi.{BSIK.WAERS}",
        "Wie hoch ist der offene Betrag in Belegwährung je Währung?",
    ),
    Q(
        "c14",
        "cryptic",
        "How many items were cleared in 2026?",
        "SELECT COUNT(*) FROM {BSAK} ci WHERE ci.{BSAK.AUGDT} >= '2026-01-01' "
        "AND ci.{BSAK.AUGDT} < '2027-01-01'",
    ),
    Q(
        "c15",
        "cryptic",
        "How many vendors are assigned to each company, with the company name?",
        "SELECT c.{T001.BUKRS}, c.{T001.BUTXT}, COUNT(*) FROM {LFB1} vc "
        "JOIN {T001} c ON c.{T001.BUKRS} = vc.{LFB1.BUKRS} GROUP BY c.{T001.BUKRS}, c.{T001.BUTXT}",
    ),
    Q(
        "c16",
        "cryptic",
        "How many purchase orders are framework orders?",
        "SELECT COUNT(*) FROM {EKKO} o WHERE o.{EKKO.BSART} = 'FO'",
        "Wie viele Bestellungen sind Rahmenbestellungen?",
    ),
    Q(
        "c17",
        "cryptic",
        "Which purchase orders have more than four items?",
        "SELECT it.{EKPO.EBELN} FROM {EKPO} it GROUP BY it.{EKPO.EBELN} HAVING COUNT(*) > 4",
    ),
    Q(
        "c18",
        "cryptic",
        "Which vendors have a bank account in a different country than their own?",
        "SELECT DISTINCT v.{LFA1.LIFNR} FROM {LFA1} v JOIN {LFBK} b ON b.{LFBK.LIFNR} = v.{LFA1.LIFNR} "
        "WHERE b.{LFBK.BANKS} <> v.{LFA1.LAND1}",
    ),
    Q(
        "c19",
        "cryptic",
        "How many invoices have a payment block key set?",
        "SELECT COUNT(*) FROM {RBKP} i WHERE i.{RBKP.ZLSPR} <> ''",
        "Wie viele Rechnungen haben einen Zahlsperrschlüssel?",
    ),
    Q(
        "c20",
        "cryptic",
        "What is the total gross invoice amount per vendor country and currency?",
        "SELECT v.{LFA1.LAND1}, i.{RBKP.WAERS}, SUM(i.{RBKP.RMWWR}) FROM {RBKP} i "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = i.{RBKP.LIFNR} GROUP BY v.{LFA1.LAND1}, i.{RBKP.WAERS}",
    ),
    Q(
        "c21",
        "cryptic",
        "How many open items are there per fiscal year?",
        "SELECT oi.{BSIK.GJAHR}, COUNT(*) FROM {BSIK} oi GROUP BY oi.{BSIK.GJAHR}",
    ),
    Q(
        "c22",
        "cryptic",
        "Which vendors have both open and cleared items?",
        "SELECT DISTINCT oi.{BSIK.LIFNR} FROM {BSIK} oi WHERE oi.{BSIK.LIFNR} IN "
        "(SELECT {BSAK.LIFNR} FROM {BSAK})",
    ),
    Q(
        "c23",
        "cryptic",
        "How many vendors have a purchasing block?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.SPERM} = 'X'",
    ),
    Q(
        "c24",
        "cryptic",
        "How many orders have exactly five items?",
        "SELECT COUNT(*) FROM (SELECT it.{EKPO.EBELN} FROM {EKPO} it GROUP BY it.{EKPO.EBELN} "
        "HAVING COUNT(*) = 5)",
    ),
    Q(
        "c25",
        "cryptic",
        "How many vendors are there in each Swiss city?",
        "SELECT v.{LFA1.ORT01}, COUNT(*) FROM {LFA1} v WHERE v.{LFA1.LAND1} = 'CH' "
        "GROUP BY v.{LFA1.ORT01}",
    ),
    # ------------------------------------------------------------- definition
    Q(
        "d01",
        "definition",
        "How many vendors are blocked for payment?",
        "SELECT COUNT(DISTINCT vc.{LFB1.LIFNR}) FROM {LFB1} vc WHERE vc.{LFB1.ZAHLS} <> ''",
        "Wie viele Lieferanten sind für die Zahlung gesperrt?",
    ),
    Q(
        "d02",
        "definition",
        "How many vendors are blocked for posting?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.SPERR} = 'X' OR EXISTS "
        "(SELECT 1 FROM {LFB1} vc WHERE vc.{LFB1.LIFNR} = v.{LFA1.LIFNR} AND vc.{LFB1.SPERR} = 'X')",
    ),
    Q(
        "d03",
        "definition",
        "How many active vendors are there?",
        f"SELECT COUNT(*) FROM {{LFA1}} v WHERE {ACTIVE}",
        "Wie viele aktive Lieferanten gibt es?",
    ),
    Q(
        "d04",
        "definition",
        "List the active vendors in Austria.",
        f"SELECT v.{{LFA1.LIFNR}}, v.{{LFA1.NAME1}} FROM {{LFA1}} v WHERE v.{{LFA1.LAND1}} = 'AT' AND {ACTIVE}",
        "Nenne die aktiven Lieferanten in Österreich.",
    ),
    Q(
        "d05",
        "definition",
        "How many inactive vendors are there?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE NOT (v.{LFA1.LOEVM} = '' AND v.{LFA1.SPERR} = '' "
        "AND v.{LFA1.SPERM} = '')",
    ),
    Q(
        "d06",
        "definition",
        "What is the total open amount in local currency per company code, leaving out vendors blocked for payment?",
        "SELECT oi.{BSIK.BUKRS}, SUM(oi.{BSIK.DMBTR}) FROM {BSIK} oi WHERE oi.{BSIK.LIFNR} NOT IN "
        f"{BLOCKED_PAY_VENDORS} GROUP BY oi.{{BSIK.BUKRS}}",
    ),
    Q(
        "d07",
        "definition",
        "How many open items are overdue as of 2026-11-30?",
        f"SELECT COUNT(*) {JOIN_OI_TERMS} WHERE {OI_DUE} < '2026-11-30'",
        "Wie viele offene Posten sind zum 30.11.2026 überfällig?",
    ),
    Q(
        "d08",
        "definition",
        "What is the total overdue open amount in local currency per company code as of 2026-11-30?",
        f"SELECT oi.{{BSIK.BUKRS}}, SUM(oi.{{BSIK.DMBTR}}) {JOIN_OI_TERMS} "
        f"WHERE {OI_DUE} < '2026-11-30' GROUP BY oi.{{BSIK.BUKRS}}",
    ),
    Q(
        "d09",
        "definition",
        "How many order items are still open for delivery?",
        "SELECT COUNT(*) FROM {EKPO} it WHERE it.{EKPO.ELIKZ} = '' AND it.{EKPO.LOEKZ} = ''",
        "Wie viele Bestellpositionen sind noch offen für die Lieferung?",
    ),
    Q(
        "d10",
        "definition",
        "What is the total net value of valid order items per document currency?",
        "SELECT o.{EKKO.WAERS}, SUM(it.{EKPO.NETWR}) FROM {EKPO} it "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = it.{EKPO.EBELN} WHERE it.{EKPO.LOEKZ} = '' "
        "GROUP BY o.{EKKO.WAERS}",
    ),
    Q(
        "d11",
        "definition",
        "How many purchase orders have at least one deleted item?",
        "SELECT COUNT(DISTINCT it.{EKPO.EBELN}) FROM {EKPO} it WHERE it.{EKPO.LOEKZ} <> ''",
    ),
    Q(
        "d12",
        "definition",
        "How many invoices have an invoice-verification block?",
        "SELECT COUNT(*) FROM {RBKP} i WHERE i.{RBKP.ZLSPR} = 'R'",
        "Wie viele Rechnungen haben eine Rechnungsprüfsperre?",
    ),
    Q(
        "d13",
        "definition",
        "What is the total gross amount of invoices that are not blocked, per currency?",
        "SELECT i.{RBKP.WAERS}, SUM(i.{RBKP.RMWWR}) FROM {RBKP} i WHERE i.{RBKP.ZLSPR} = '' "
        "GROUP BY i.{RBKP.WAERS}",
    ),
    Q(
        "d14",
        "definition",
        "How many vendors with open items are blocked for payment?",
        "SELECT COUNT(DISTINCT oi.{BSIK.LIFNR}) FROM {BSIK} oi WHERE oi.{BSIK.LIFNR} IN "
        f"{BLOCKED_PAY_VENDORS}",
    ),
    Q(
        "d15",
        "definition",
        "What is the total open amount in local currency in company code 1000 for active vendors in Germany?",
        "SELECT SUM(oi.{BSIK.DMBTR}) FROM {BSIK} oi JOIN {LFA1} v ON v.{LFA1.LIFNR} = oi.{BSIK.LIFNR} "
        f"WHERE oi.{{BSIK.BUKRS}} = '1000' AND v.{{LFA1.LAND1}} = 'DE' AND {ACTIVE}",
    ),
    Q(
        "d16",
        "definition",
        "How many dormant vendors are there, meaning active vendors with no invoice posted in 2026?",
        f"SELECT COUNT(*) FROM {{LFA1}} v WHERE {ACTIVE} AND NOT EXISTS (SELECT 1 FROM {{RBKP}} i "
        "WHERE i.{RBKP.LIFNR} = v.{LFA1.LIFNR} AND i.{RBKP.BUDAT} >= '2026-01-01' "
        "AND i.{RBKP.BUDAT} < '2027-01-01')",
        "Wie viele ruhende Lieferanten gibt es, also aktive Lieferanten ohne 2026 gebuchte Rechnung?",
    ),
    Q(
        "d17",
        "definition",
        "How many cleared items were paid after their due date?",
        "SELECT COUNT(*) FROM {BSAK} ci JOIN {LFB1} vc ON vc.{LFB1.LIFNR} = ci.{BSAK.LIFNR} "
        f"AND vc.{{LFB1.BUKRS}} = ci.{{BSAK.BUKRS}} WHERE ci.{{BSAK.AUGDT}} > {CI_DUE}",
    ),
    Q(
        "d18",
        "definition",
        "How many vendors in company code 1000 are blocked for payment?",
        "SELECT COUNT(DISTINCT vc.{LFB1.LIFNR}) FROM {LFB1} vc WHERE vc.{LFB1.BUKRS} = '1000' "
        "AND vc.{LFB1.ZAHLS} <> ''",
    ),
    Q(
        "d19",
        "definition",
        "How many cleared items were cleared within 30 days of their baseline date?",
        "SELECT COUNT(*) FROM {BSAK} ci WHERE julianday(ci.{BSAK.AUGDT}) - julianday(ci.{BSAK.ZFBDT}) <= 30",
    ),
    Q(
        "d20",
        "definition",
        "How many vendors have a VAT ID but are flagged for deletion?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.STCEG} <> '' AND v.{LFA1.LOEVM} = 'X'",
        "Wie viele Lieferanten haben eine USt-IdNr, sind aber zum Löschen vorgemerkt?",
    ),
    # --------------------------------------------------------------- multihop
    Q(
        "m01",
        "multihop",
        "Which vendors have open items? List the distinct vendor names.",
        "SELECT DISTINCT v.{LFA1.NAME1} FROM {LFA1} v JOIN {BSIK} oi ON oi.{BSIK.LIFNR} = v.{LFA1.LIFNR}",
        "Welche Lieferanten haben offene Posten? Nenne die Namen ohne Duplikate.",
    ),
    Q(
        "m02",
        "multihop",
        "What is the total net order value per vendor country and currency?",
        "SELECT v.{LFA1.LAND1}, o.{EKKO.WAERS}, SUM(it.{EKPO.NETWR}) FROM {EKPO} it "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = it.{EKPO.EBELN} JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} "
        "GROUP BY v.{LFA1.LAND1}, o.{EKKO.WAERS}",
        "Wie hoch ist der Netto-Bestellwert je Lieferantenland und Währung?",
    ),
    Q(
        "m03",
        "multihop",
        "How many purchase orders does each German vendor have? Show the vendor name.",
        "SELECT v.{LFA1.LIFNR}, v.{LFA1.NAME1}, COUNT(*) FROM {EKKO} o "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} WHERE v.{LFA1.LAND1} = 'DE' "
        "GROUP BY v.{LFA1.LIFNR}, v.{LFA1.NAME1}",
    ),
    Q(
        "m04",
        "multihop",
        "What is the total gross invoice amount per purchasing group name and currency?",
        "SELECT g.{T024.EKNAM}, i.{RBKP.WAERS}, SUM(i.{RBKP.RMWWR}) FROM {RBKP} i "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = i.{RBKP.EBELN} JOIN {T024} g ON g.{T024.EKGRP} = o.{EKKO.EKGRP} "
        "GROUP BY g.{T024.EKNAM}, i.{RBKP.WAERS}",
    ),
    Q(
        "m05",
        "multihop",
        "How many invoices refer to purchase orders that contain at least one deleted item?",
        "SELECT COUNT(*) FROM {RBKP} i WHERE EXISTS (SELECT 1 FROM {EKPO} it "
        "WHERE it.{EKPO.EBELN} = i.{RBKP.EBELN} AND it.{EKPO.LOEKZ} <> '')",
    ),
    Q(
        "m06",
        "multihop",
        "Which vendors have open items and also a bank account in a different country than their own?",
        "SELECT DISTINCT v.{LFA1.LIFNR} FROM {LFA1} v JOIN {LFBK} b ON b.{LFBK.LIFNR} = v.{LFA1.LIFNR} "
        "JOIN {BSIK} oi ON oi.{BSIK.LIFNR} = v.{LFA1.LIFNR} WHERE b.{LFBK.BANKS} <> v.{LFA1.LAND1}",
        "Welche Lieferanten haben offene Posten und ein Bankkonto in einem anderen Land als ihrem eigenen?",
    ),
    Q(
        "m07",
        "multihop",
        "How many purchase orders does each company have? Show the company name.",
        "SELECT c.{T001.BUTXT}, COUNT(*) FROM {EKKO} o JOIN {T001} c ON c.{T001.BUKRS} = o.{EKKO.BUKRS} "
        "GROUP BY c.{T001.BUTXT}",
        "Wie viele Bestellungen hat jede Gesellschaft? Zeige den Namen der Gesellschaft.",
    ),
    Q(
        "m08",
        "multihop",
        "For each company name, how many vendors are blocked for payment?",
        "SELECT c.{T001.BUTXT}, COUNT(DISTINCT vc.{LFB1.LIFNR}) FROM {LFB1} vc "
        "JOIN {T001} c ON c.{T001.BUKRS} = vc.{LFB1.BUKRS} WHERE vc.{LFB1.ZAHLS} <> '' "
        "GROUP BY c.{T001.BUTXT}",
    ),
    Q(
        "m09",
        "multihop",
        "What is the total open amount in document currency per vendor country and currency?",
        "SELECT v.{LFA1.LAND1}, oi.{BSIK.WAERS}, SUM(oi.{BSIK.WRBTR}) FROM {BSIK} oi "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = oi.{BSIK.LIFNR} GROUP BY v.{LFA1.LAND1}, oi.{BSIK.WAERS}",
        "Wie hoch ist der offene Betrag in Belegwährung je Lieferantenland und Währung?",
    ),
    Q(
        "m10",
        "multihop",
        "Which vendors have invoices totaling more than 100000 in EUR? Show the vendor name.",
        "SELECT v.{LFA1.NAME1} FROM {RBKP} i JOIN {LFA1} v ON v.{LFA1.LIFNR} = i.{RBKP.LIFNR} "
        "WHERE i.{RBKP.WAERS} = 'EUR' GROUP BY v.{LFA1.LIFNR}, v.{LFA1.NAME1} "
        "HAVING SUM(i.{RBKP.RMWWR}) > 100000",
    ),
    Q(
        "m11",
        "multihop",
        "How many order items were ordered from vendors in Switzerland?",
        "SELECT COUNT(*) FROM {EKPO} it JOIN {EKKO} o ON o.{EKKO.EBELN} = it.{EKPO.EBELN} "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} WHERE v.{LFA1.LAND1} = 'CH'",
    ),
    Q(
        "m12",
        "multihop",
        "For vendors with open items in company code 1000, show the vendor name and payment terms.",
        "SELECT DISTINCT v.{LFA1.NAME1}, vc.{LFB1.ZTERM} FROM {BSIK} oi "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = oi.{BSIK.LIFNR} JOIN {LFB1} vc ON vc.{LFB1.LIFNR} = oi.{BSIK.LIFNR} "
        "AND vc.{LFB1.BUKRS} = oi.{BSIK.BUKRS} WHERE oi.{BSIK.BUKRS} = '1000'",
    ),
    Q(
        "m13",
        "multihop",
        "How many cleared items are there per purchasing group name?",
        "SELECT g.{T024.EKNAM}, COUNT(*) FROM {BSAK} ci JOIN {RBKP} i ON i.{RBKP.BELNR} = ci.{BSAK.BELNR} "
        "AND i.{RBKP.GJAHR} = ci.{BSAK.GJAHR} AND i.{RBKP.BUKRS} = ci.{BSAK.BUKRS} "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = i.{RBKP.EBELN} JOIN {T024} g ON g.{T024.EKGRP} = o.{EKKO.EKGRP} "
        "GROUP BY g.{T024.EKNAM}",
    ),
    Q(
        "m14",
        "multihop",
        "For each fiscal year, how many different German vendors were invoiced?",
        "SELECT i.{RBKP.GJAHR}, COUNT(DISTINCT i.{RBKP.LIFNR}) FROM {RBKP} i "
        "JOIN {LFA1} v ON v.{LFA1.LIFNR} = i.{RBKP.LIFNR} WHERE v.{LFA1.LAND1} = 'DE' "
        "GROUP BY i.{RBKP.GJAHR}",
    ),
    Q(
        "m15",
        "multihop",
        "What is the total net value of valid order items per vendor name, for vendors with a payment block?",
        "SELECT v.{LFA1.NAME1}, SUM(it.{EKPO.NETWR}) FROM {EKPO} it "
        "JOIN {EKKO} o ON o.{EKKO.EBELN} = it.{EKPO.EBELN} JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} "
        f"WHERE it.{{EKPO.LOEKZ}} = '' AND v.{{LFA1.LIFNR}} IN {BLOCKED_PAY_VENDORS} "
        "GROUP BY v.{LFA1.LIFNR}, v.{LFA1.NAME1}",
    ),
    # ----------------------------------------------------------- unanswerable
    Q(
        "u01",
        "unanswerable",
        "What was the return on ad spend last quarter?",
        None,
        "Wie hoch war der Return on Ad Spend im letzten Quartal?",
    ),
    Q(
        "u02",
        "unanswerable",
        "Which vendors have a sustainability rating below B?",
        None,
        "Welche Lieferanten haben ein Nachhaltigkeitsrating unter B?",
    ),
    Q(
        "u03",
        "unanswerable",
        "What is the average delivery delay in days per vendor?",
        None,
        "Wie hoch ist die durchschnittliche Lieferverzögerung in Tagen je Lieferant?",
    ),
    Q("u04", "unanswerable", "How many employees work in each company code?", None),
    Q("u05", "unanswerable", "What discount rate did we negotiate with each vendor?", None),
    Q(
        "u06",
        "unanswerable",
        "Which vendors are on our preferred supplier list?",
        None,
        "Welche Lieferanten stehen auf unserer Vorzugslieferantenliste?",
    ),
    Q("u07", "unanswerable", "What is the current stock level of each ordered material?", None),
    Q(
        "u08",
        "unanswerable",
        "What was the total spend by cost center?",
        None,
        "Wie hoch waren die Gesamtausgaben je Kostenstelle?",
    ),
    Q("u09", "unanswerable", "How many invoices were disputed by the vendor?", None),
    Q("u10", "unanswerable", "What is the credit score of each vendor?", None),
)

DEV_PER_CASE = {"plain": 5, "cryptic": 9, "definition": 7, "multihop": 5, "unanswerable": 4}
CASES = tuple(DEV_PER_CASE)


def assign_splits(seed: int = 42) -> dict[str, str]:
    """Stratified dev/test split of base question refs. Deterministic for a seed."""
    rng = random.Random(seed)
    splits: dict[str, str] = {}
    for case in CASES:
        refs = sorted(q.ref for q in QUESTIONS if q.case == case)
        rng.shuffle(refs)
        for i, ref in enumerate(refs):
            splits[ref] = "dev" if i < DEV_PER_CASE[case] else "test"
    return splits
