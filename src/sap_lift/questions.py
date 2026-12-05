"""Question set: English base questions, German paraphrases, unanswerable questions.

The questions are what people in a German manufacturing company ask of their ERP and
shop-floor data. Each carries a ``persona`` (maintenance, production, quality,
purchasing, plant manager, IT/OT data owner), the roles that ask these questions at a
German machine builder or manufacturer.

Gold SQL is written once in SAP technical names with placeholders and rendered per
naming variant, so the two variants are equivalent by construction:

    {EQUI}          -> table name
    {EQUI.EQUNR}    -> column name (unqualified; the template writes the alias)

Case types
    plain         one table, one condition, no business rule
    cryptic       needs coded tables or columns interpreted (EQART, AUART, ZSTAT, ...)
    definition    needs a business rule that is not a column (active, overdue, late, ...)
    multihop      2 to 4 tables joined
    unanswerable  the data cannot answer it; correct behavior is to say so

Business rules used by the `definition` questions (written down here so the gold SQL is
auditable). "As of" is always 2026-11-30.
    active machine         EQUI.LVORM = '' and EQUI.AUSDT = ''
    critical machine       EQUI.ABCKZ = 'A'
    unplanned downtime     ZMDE.ZSTAT = 'U'
    breakdown order        AFIH.AUART = 'PM01' (PM02 preventive, PM03 inspection)
    open maintenance order AFIH.STTXT in ('CRTD', 'REL')
    overdue                open and the planned finish date is before 2026-11-30
    late production order  finished after the planned finish (GETRI > GLTRP), or not
                           finished (GETRI = '') and GLTRP before 2026-11-30
    open purchase item     EKPO.ELIKZ = '' and EKPO.LOEKZ = ''
    late delivery          EKPO.WEDAT <> '' and EKPO.WEDAT > EKPO.EINDT
    below reorder point    spare part (MTART 'ERSA') with planning type VB whose summed
                           unrestricted stock in the plant is below MARC.MINBE
    active vendor          LFA1.LOEVM = '' and LFA1.SPERM = ''
    open complaint         QMEL.QMDAB = ''
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from .schema import Variant, column_name, table_name

_PLACEHOLDER = re.compile(r"\{([A-Z0-9]+)(?:\.([A-Z0-9]+))?\}")

PERSONAS = ("maintenance", "production", "quality", "purchasing", "plant_manager", "it_ot")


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
    persona: str = ""


ACTIVE_EQ = "e.{EQUI.LVORM} = '' AND e.{EQUI.AUSDT} = ''"
OPEN_MO = "o.{AFIH.STTXT} IN ('CRTD', 'REL')"
NOV_STATE = "s.{ZMDE.DATUM} >= '2026-11-01' AND s.{ZMDE.DATUM} < '2026-12-01'"
STATE_EQ = "{ZMDE} s JOIN {EQUI} e ON e.{EQUI.EQUNR} = s.{ZMDE.EQUNR}"
LATE_PROD = (
    "(p.{AFKO.GETRI} <> '' AND p.{AFKO.GETRI} > p.{AFKO.GLTRP}) "
    "OR (p.{AFKO.GETRI} = '' AND p.{AFKO.GLTRP} < '2026-11-30')"
)
OPEN_ITEM = "i.{EKPO.ELIKZ} = '' AND i.{EKPO.LOEKZ} = ''"
LATE_ITEM = "i.{EKPO.WEDAT} <> '' AND i.{EKPO.WEDAT} > i.{EKPO.EINDT}"

QUESTIONS: tuple[Q, ...] = (
    # ------------------------------------------------------------------ plain
    Q(
        "p01",
        "plain",
        "How many machines are in the equipment list?",
        "SELECT COUNT(*) FROM {EQUI}",
        persona="it_ot",
    ),
    Q(
        "p02",
        "plain",
        "How many machines are assigned to plant 1000?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.WERKS} = '1000'",
        "Wie viele Maschinen sind dem Werk 1000 zugeordnet?",
        "plant_manager",
    ),
    Q(
        "p03",
        "plain",
        "How many maintenance orders were created in 2026?",
        "SELECT COUNT(*) FROM {AFIH} o WHERE o.{AFIH.ERDAT} >= '2026-01-01' "
        "AND o.{AFIH.ERDAT} < '2027-01-01'",
        "Wie viele Instandhaltungsaufträge wurden 2026 angelegt?",
        "maintenance",
    ),
    Q(
        "p04",
        "plain",
        "How many production orders have a basic start date in October 2026?",
        "SELECT COUNT(*) FROM {AFKO} p WHERE p.{AFKO.GSTRP} >= '2026-10-01' "
        "AND p.{AFKO.GSTRP} < '2026-11-01'",
        "Wie viele Fertigungsaufträge haben ihren Starttermin im Oktober 2026?",
        "production",
    ),
    Q(
        "p05",
        "plain",
        "List the descriptions of all work centers in plant 2000.",
        "SELECT w.{CRHD.KTEXT} FROM {CRHD} w WHERE w.{CRHD.WERKS} = '2000'",
        persona="production",
    ),
    Q(
        "p06",
        "plain",
        "How many quality notifications were logged in November 2026?",
        "SELECT COUNT(*) FROM {QMEL} n WHERE n.{QMEL.QMDAT} >= '2026-11-01' "
        "AND n.{QMEL.QMDAT} < '2026-12-01'",
        "Wie viele Qualitätsmeldungen wurden im November 2026 erfasst?",
        "quality",
    ),
    Q(
        "p07",
        "plain",
        "Show the number of vendors per country.",
        "SELECT v.{LFA1.LAND1}, COUNT(*) FROM {LFA1} v GROUP BY v.{LFA1.LAND1}",
        "Zeige die Anzahl der Lieferanten je Land.",
        "purchasing",
    ),
    Q(
        "p08",
        "plain",
        "How many purchase orders were placed in 2026?",
        "SELECT COUNT(*) FROM {EKKO} o WHERE o.{EKKO.BEDAT} >= '2026-01-01' "
        "AND o.{EKKO.BEDAT} < '2027-01-01'",
        "Wie viele Bestellungen wurden 2026 aufgegeben?",
        "purchasing",
    ),
    Q(
        "p09",
        "plain",
        "Which plants exist and what are their names?",
        "SELECT t.{T001W.WERKS}, t.{T001W.NAME1} FROM {T001W} t",
        "Welche Werke gibt es und wie heißen sie?",
        "plant_manager",
    ),
    Q(
        "p10",
        "plain",
        "How many materials are in the material master?",
        "SELECT COUNT(*) FROM {MARA}",
        persona="it_ot",
    ),
    Q(
        "p11",
        "plain",
        "How many machines were built in 2020 or later?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.BAUJJ} >= '2020'",
        persona="it_ot",
    ),
    Q(
        "p12",
        "plain",
        "How many purchase order items are there in total?",
        "SELECT COUNT(*) FROM {EKPO}",
        persona="purchasing",
    ),
    Q(
        "p13",
        "plain",
        "What is the total planned quantity of the production orders starting in March 2026?",
        "SELECT SUM(p.{AFKO.GAMNG}) FROM {AFKO} p WHERE p.{AFKO.GSTRP} >= '2026-03-01' "
        "AND p.{AFKO.GSTRP} < '2026-04-01'",
        persona="production",
    ),
    Q(
        "p14",
        "plain",
        "How many vendors are located in Germany?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.LAND1} = 'DE'",
        "Wie viele Lieferanten sitzen in Deutschland?",
        "purchasing",
    ),
    Q(
        "p15",
        "plain",
        "How many machine state records exist for 15 November 2026?",
        "SELECT COUNT(*) FROM {ZMDE} s WHERE s.{ZMDE.DATUM} = '2026-11-15'",
        persona="it_ot",
    ),
    # ----------------------------------------------------------------- cryptic
    Q(
        "c01",
        "cryptic",
        "How many machines are conveyors?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.EQART} = 'CNV'",
        "Wie viele Maschinen sind Förderbänder?",
        "maintenance",
    ),
    Q(
        "c02",
        "cryptic",
        "How many breakdown maintenance orders were created in 2026?",
        "SELECT COUNT(*) FROM {AFIH} o WHERE o.{AFIH.AUART} = 'PM01' "
        "AND o.{AFIH.ERDAT} >= '2026-01-01' AND o.{AFIH.ERDAT} < '2027-01-01'",
        "Wie viele Störungsaufträge wurden 2026 angelegt?",
        "maintenance",
    ),
    Q(
        "c03",
        "cryptic",
        "How many preventive maintenance orders exist in the system?",
        "SELECT COUNT(*) FROM {AFIH} o WHERE o.{AFIH.AUART} = 'PM02'",
        persona="maintenance",
    ),
    Q(
        "c04",
        "cryptic",
        "How many machines are rated as critical (class A)?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.ABCKZ} = 'A'",
        persona="maintenance",
    ),
    Q(
        "c05",
        "cryptic",
        "What is the total scrap quantity booked on production orders?",
        "SELECT SUM(p.{AFKO.IASMG}) FROM {AFKO} p",
        persona="quality",
    ),
    Q(
        "c06",
        "cryptic",
        "How many minutes of unplanned stops are recorded in the machine data in total?",
        "SELECT SUM(s.{ZMDE.DAUER}) FROM {ZMDE} s WHERE s.{ZMDE.ZSTAT} = 'U'",
        "Wie viele Minuten ungeplanter Stillstand sind in den Maschinendaten insgesamt erfasst?",
        "it_ot",
    ),
    Q(
        "c07",
        "cryptic",
        "How many unplanned stops were caused by electrical faults?",
        "SELECT COUNT(*) FROM {ZMDE} s WHERE s.{ZMDE.ZSTAT} = 'U' AND s.{ZMDE.STGRU} = 'E02'",
        persona="maintenance",
    ),
    Q(
        "c08",
        "cryptic",
        "How many production orders are currently released?",
        "SELECT COUNT(*) FROM {AFKO} p WHERE p.{AFKO.STTXT} = 'REL'",
        "Wie viele Fertigungsaufträge sind aktuell freigegeben?",
        "production",
    ),
    Q(
        "c09",
        "cryptic",
        "How many supplier complaints are in the quality notifications?",
        "SELECT COUNT(*) FROM {QMEL} n WHERE n.{QMEL.QMART} = 'Q3'",
        "Wie viele Lieferantenreklamationen gibt es in den Qualitätsmeldungen?",
        "quality",
    ),
    Q(
        "c10",
        "cryptic",
        "How many customer complaints were logged in 2026?",
        "SELECT COUNT(*) FROM {QMEL} n WHERE n.{QMEL.QMART} = 'Q1' "
        "AND n.{QMEL.QMDAT} >= '2026-01-01' AND n.{QMEL.QMDAT} < '2027-01-01'",
        persona="quality",
    ),
    Q(
        "c11",
        "cryptic",
        "How many spare parts exist in the material master?",
        "SELECT COUNT(*) FROM {MARA} m WHERE m.{MARA.MTART} = 'ERSA'",
        "Wie viele Ersatzteile gibt es im Materialstamm?",
        "maintenance",
    ),
    Q(
        "c12",
        "cryptic",
        "How many finished products are in the material master and not flagged for deletion?",
        "SELECT COUNT(*) FROM {MARA} m WHERE m.{MARA.MTART} = 'FERT' AND m.{MARA.LVORM} = ''",
        persona="it_ot",
    ),
    Q(
        "c13",
        "cryptic",
        "Which work centers are maintenance work centers? Give code and description.",
        "SELECT DISTINCT w.{CRHD.ARBPL}, w.{CRHD.KTEXT} FROM {CRHD} w WHERE w.{CRHD.VERWE} = '0005'",
        persona="maintenance",
    ),
    Q(
        "c14",
        "cryptic",
        "How many machines have no work center assigned?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.ARBPL} = ''",
        "Wie viele Maschinen haben keinen Arbeitsplatz zugeordnet?",
        "it_ot",
    ),
    Q(
        "c15",
        "cryptic",
        "How many purchase order items are marked as delivery completed?",
        "SELECT COUNT(*) FROM {EKPO} i WHERE i.{EKPO.ELIKZ} = 'X'",
        persona="purchasing",
    ),
    Q(
        "c16",
        "cryptic",
        "How many machines have a decommissioning date?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.AUSDT} <> ''",
        persona="it_ot",
    ),
    Q(
        "c17",
        "cryptic",
        "What is the total unrestricted stock in storage location 0002?",
        "SELECT SUM(d.{MARD.LABST}) FROM {MARD} d WHERE d.{MARD.LGORT} = '0002'",
        persona="purchasing",
    ),
    Q(
        "c18",
        "cryptic",
        "For how many material and plant combinations is reorder-point planning (type VB) used?",
        "SELECT COUNT(*) FROM {MARC} c WHERE c.{MARC.DISMM} = 'VB'",
        persona="purchasing",
    ),
    Q(
        "c19",
        "cryptic",
        "How many purchase order items are flagged as deleted?",
        "SELECT COUNT(*) FROM {EKPO} i WHERE i.{EKPO.LOEKZ} = 'L'",
        persona="it_ot",
    ),
    Q(
        "c20",
        "cryptic",
        "How many vendors are one-time vendors?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.KTOKK} = 'ONET'",
        persona="purchasing",
    ),
    Q(
        "c21",
        "cryptic",
        "Show the number of machines per equipment type.",
        "SELECT e.{EQUI.EQART}, COUNT(*) FROM {EQUI} e GROUP BY e.{EQUI.EQART}",
        "Zeige die Anzahl der Maschinen je Anlagenart.",
        "maintenance",
    ),
    Q(
        "c22",
        "cryptic",
        "How many work hours were booked on breakdown orders in total?",
        "SELECT SUM(o.{AFIH.ARBEI}) FROM {AFIH} o WHERE o.{AFIH.AUART} = 'PM01'",
        persona="maintenance",
    ),
    Q(
        "c23",
        "cryptic",
        "How many unplanned stops did machine 10000013 have?",
        "SELECT COUNT(*) FROM {ZMDE} s WHERE s.{ZMDE.EQUNR} = '10000013' AND s.{ZMDE.ZSTAT} = 'U'",
        persona="maintenance",
    ),
    Q(
        "c24",
        "cryptic",
        "How many spare-part reservation lines were fully withdrawn?",
        "SELECT COUNT(*) FROM {RESB} r WHERE r.{RESB.ENMNG} >= r.{RESB.BDMNG}",
        persona="maintenance",
    ),
    Q(
        "c25",
        "cryptic",
        "How many quality notifications were raised against a production order?",
        "SELECT COUNT(*) FROM {QMEL} n WHERE n.{QMEL.AUFNR} <> ''",
        persona="quality",
    ),
    # -------------------------------------------------------------- definition
    Q(
        "d01",
        "definition",
        "Which critical machines had unplanned downtime in November 2026, and how many "
        "minutes each?",
        "SELECT e.{EQUI.EQUNR}, SUM(s.{ZMDE.DAUER}) FROM " + STATE_EQ + " "
        "WHERE e.{EQUI.ABCKZ} = 'A' AND s.{ZMDE.ZSTAT} = 'U' AND " + NOV_STATE + " "
        "GROUP BY e.{EQUI.EQUNR}",
        "Welche kritischen Maschinen hatten im November 2026 ungeplanten Stillstand, und "
        "wie viele Minuten jeweils?",
        "maintenance",
    ),
    Q(
        "d02",
        "definition",
        "Which machine had the most unplanned downtime minutes in November 2026?",
        "SELECT s.{ZMDE.EQUNR} FROM {ZMDE} s WHERE s.{ZMDE.ZSTAT} = 'U' AND " + NOV_STATE + " "
        "GROUP BY s.{ZMDE.EQUNR} HAVING SUM(s.{ZMDE.DAUER}) = ("
        "SELECT MAX(t.total) FROM (SELECT SUM(s2.{ZMDE.DAUER}) AS total FROM {ZMDE} s2 "
        "WHERE s2.{ZMDE.ZSTAT} = 'U' AND s2.{ZMDE.DATUM} >= '2026-11-01' "
        "AND s2.{ZMDE.DATUM} < '2026-12-01' GROUP BY s2.{ZMDE.EQUNR}) t)",
        persona="production",
    ),
    Q(
        "d03",
        "definition",
        "How many maintenance orders are open and overdue as of 30 November 2026?",
        "SELECT COUNT(*) FROM {AFIH} o WHERE " + OPEN_MO + " AND o.{AFIH.GLTRP} < '2026-11-30'",
        "Wie viele Instandhaltungsaufträge sind zum 30. November 2026 offen und überfällig?",
        "maintenance",
    ),
    Q(
        "d04",
        "definition",
        "How many breakdown orders are still open?",
        "SELECT COUNT(*) FROM {AFIH} o WHERE o.{AFIH.AUART} = 'PM01' AND " + OPEN_MO,
        persona="maintenance",
    ),
    Q(
        "d05",
        "definition",
        "How many critical machines had more than 3 breakdown orders in 2026?",
        "SELECT COUNT(*) FROM (SELECT e.{EQUI.EQUNR} FROM {EQUI} e JOIN {AFIH} o "
        "ON o.{AFIH.EQUNR} = e.{EQUI.EQUNR} WHERE e.{EQUI.ABCKZ} = 'A' "
        "AND o.{AFIH.AUART} = 'PM01' AND o.{AFIH.ERDAT} >= '2026-01-01' "
        "AND o.{AFIH.ERDAT} < '2027-01-01' GROUP BY e.{EQUI.EQUNR} HAVING COUNT(*) > 3)",
        persona="plant_manager",
    ),
    Q(
        "d06",
        "definition",
        "Which active machines had no preventive maintenance completed in the 120 days "
        "before 30 November 2026?",
        "SELECT e.{EQUI.EQUNR} FROM {EQUI} e WHERE " + ACTIVE_EQ + " AND e.{EQUI.EQUNR} NOT IN "
        "(SELECT o.{AFIH.EQUNR} FROM {AFIH} o WHERE o.{AFIH.AUART} = 'PM02' "
        "AND o.{AFIH.IDAT2} <> '' AND o.{AFIH.IDAT2} >= '2026-08-02')",
        persona="maintenance",
    ),
    Q(
        "d07",
        "definition",
        "How many production orders are late as of 30 November 2026?",
        "SELECT COUNT(*) FROM {AFKO} p WHERE " + LATE_PROD,
        "Wie viele Fertigungsaufträge sind zum 30. November 2026 verspätet?",
        "production",
    ),
    Q(
        "d08",
        "definition",
        "How many production orders were finished late in October 2026?",
        "SELECT COUNT(*) FROM {AFKO} p WHERE p.{AFKO.GETRI} >= '2026-10-01' "
        "AND p.{AFKO.GETRI} < '2026-11-01' AND p.{AFKO.GETRI} > p.{AFKO.GLTRP}",
        persona="production",
    ),
    Q(
        "d09",
        "definition",
        "Which production orders are still open and past their planned finish date as of "
        "30 November 2026?",
        "SELECT p.{AFKO.AUFNR} FROM {AFKO} p WHERE p.{AFKO.STTXT} IN ('CRTD', 'REL') "
        "AND p.{AFKO.GLTRP} < '2026-11-30'",
        persona="production",
    ),
    Q(
        "d10",
        "definition",
        "Which work center, within its plant, produced the most scrap quantity in 2026?",
        "SELECT p.{AFKO.WERKS}, p.{AFKO.ARBPL} FROM {AFKO} p WHERE p.{AFKO.GSTRP} >= '2026-01-01' "
        "AND p.{AFKO.GSTRP} < '2027-01-01' GROUP BY p.{AFKO.WERKS}, p.{AFKO.ARBPL} "
        "HAVING SUM(p.{AFKO.IASMG}) = (SELECT MAX(t.total) FROM (SELECT SUM(p2.{AFKO.IASMG}) "
        "AS total FROM {AFKO} p2 WHERE p2.{AFKO.GSTRP} >= '2026-01-01' "
        "AND p2.{AFKO.GSTRP} < '2027-01-01' GROUP BY p2.{AFKO.WERKS}, p2.{AFKO.ARBPL}) t)",
        persona="quality",
    ),
    Q(
        "d11",
        "definition",
        "How many spare parts under reorder-point planning are below their reorder point "
        "in plant 1000?",
        "SELECT COUNT(*) FROM (SELECT c.{MARC.MATNR} FROM {MARC} c JOIN {MARA} m "
        "ON m.{MARA.MATNR} = c.{MARC.MATNR} LEFT JOIN {MARD} d ON d.{MARD.MATNR} = c.{MARC.MATNR} "
        "AND d.{MARD.WERKS} = c.{MARC.WERKS} WHERE c.{MARC.WERKS} = '1000' "
        "AND m.{MARA.MTART} = 'ERSA' AND c.{MARC.DISMM} = 'VB' "
        "GROUP BY c.{MARC.MATNR}, c.{MARC.MINBE} "
        "HAVING COALESCE(SUM(d.{MARD.LABST}), 0) < c.{MARC.MINBE})",
        persona="purchasing",
    ),
    Q(
        "d12",
        "definition",
        "How many spare parts have at least one open purchase order item?",
        "SELECT COUNT(DISTINCT i.{EKPO.MATNR}) FROM {EKPO} i JOIN {MARA} m "
        "ON m.{MARA.MATNR} = i.{EKPO.MATNR} WHERE m.{MARA.MTART} = 'ERSA' AND " + OPEN_ITEM,
        "Bei wie vielen Ersatzteilen gibt es mindestens eine offene Bestellposition?",
        "purchasing",
    ),
    Q(
        "d13",
        "definition",
        "How many purchase order items are overdue as of 30 November 2026?",
        "SELECT COUNT(*) FROM {EKPO} i WHERE " + OPEN_ITEM + " AND i.{EKPO.EINDT} < '2026-11-30'",
        persona="purchasing",
    ),
    Q(
        "d14",
        "definition",
        "How many purchase order items were delivered late?",
        "SELECT COUNT(*) FROM {EKPO} i WHERE " + LATE_ITEM,
        persona="purchasing",
    ),
    Q(
        "d15",
        "definition",
        "Which vendors delivered more than 12 items late?",
        "SELECT o.{EKKO.LIFNR} FROM {EKPO} i JOIN {EKKO} o ON o.{EKKO.EBELN} = i.{EKPO.EBELN} "
        "WHERE " + LATE_ITEM + " GROUP BY o.{EKKO.LIFNR} HAVING COUNT(*) > 12",
        persona="purchasing",
    ),
    Q(
        "d16",
        "definition",
        "How many vendors are active?",
        "SELECT COUNT(*) FROM {LFA1} v WHERE v.{LFA1.LOEVM} = '' AND v.{LFA1.SPERM} = ''",
        persona="it_ot",
    ),
    Q(
        "d17",
        "definition",
        "How many supplier complaints are still open?",
        "SELECT COUNT(*) FROM {QMEL} n WHERE n.{QMEL.QMART} = 'Q3' AND n.{QMEL.QMDAB} = ''",
        "Wie viele Lieferantenreklamationen sind noch offen?",
        "quality",
    ),
    Q(
        "d18",
        "definition",
        "How many machines are active?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE " + ACTIVE_EQ,
        persona="it_ot",
    ),
    Q(
        "d19",
        "definition",
        "How many critical machines are active?",
        "SELECT COUNT(*) FROM {EQUI} e WHERE e.{EQUI.ABCKZ} = 'A' AND " + ACTIVE_EQ,
        persona="plant_manager",
    ),
    Q(
        "d20",
        "definition",
        "How many machines had more than 600 minutes of unplanned downtime in November 2026?",
        "SELECT COUNT(*) FROM (SELECT s.{ZMDE.EQUNR} FROM {ZMDE} s WHERE s.{ZMDE.ZSTAT} = 'U' "
        "AND " + NOV_STATE + " GROUP BY s.{ZMDE.EQUNR} HAVING SUM(s.{ZMDE.DAUER}) > 600)",
        persona="plant_manager",
    ),
    # --------------------------------------------------------------- multihop
    Q(
        "m01",
        "multihop",
        "How many minutes of unplanned downtime did each plant have in November 2026? "
        "Show the plant name.",
        "SELECT t.{T001W.NAME1}, SUM(s.{ZMDE.DAUER}) FROM " + STATE_EQ + " "
        "JOIN {T001W} t ON t.{T001W.WERKS} = e.{EQUI.WERKS} "
        "WHERE s.{ZMDE.ZSTAT} = 'U' AND " + NOV_STATE + " GROUP BY t.{T001W.NAME1}",
        "Wie viele Minuten ungeplanter Stillstand hatte jedes Werk im November 2026? "
        "Zeige den Werksnamen.",
        "plant_manager",
    ),
    Q(
        "m02",
        "multihop",
        "How many breakdown orders were created in 2026 in each plant? Show the plant name.",
        "SELECT t.{T001W.NAME1}, COUNT(*) FROM {AFIH} o JOIN {EQUI} e "
        "ON e.{EQUI.EQUNR} = o.{AFIH.EQUNR} JOIN {T001W} t ON t.{T001W.WERKS} = e.{EQUI.WERKS} "
        "WHERE o.{AFIH.AUART} = 'PM01' AND o.{AFIH.ERDAT} >= '2026-01-01' "
        "AND o.{AFIH.ERDAT} < '2027-01-01' GROUP BY t.{T001W.NAME1}",
        persona="maintenance",
    ),
    Q(
        "m03",
        "multihop",
        "Which vendors had supplier complaints about spare parts? Show the vendor name.",
        "SELECT DISTINCT v.{LFA1.NAME1} FROM {QMEL} n JOIN {LFA1} v "
        "ON v.{LFA1.LIFNR} = n.{QMEL.LIFNR} JOIN {MARA} m ON m.{MARA.MATNR} = n.{QMEL.MATNR} "
        "WHERE n.{QMEL.QMART} = 'Q3' AND m.{MARA.MTART} = 'ERSA'",
        persona="quality",
    ),
    Q(
        "m04",
        "multihop",
        "What is the total quantity withdrawn per spare part on breakdown orders? "
        "Show the spare part description.",
        "SELECT m.{MARA.MAKTX}, SUM(r.{RESB.ENMNG}) FROM {RESB} r JOIN {AFIH} o "
        "ON o.{AFIH.AUFNR} = r.{RESB.AUFNR} JOIN {MARA} m ON m.{MARA.MATNR} = r.{RESB.MATNR} "
        "WHERE o.{AFIH.AUART} = 'PM01' GROUP BY m.{MARA.MAKTX} HAVING SUM(r.{RESB.ENMNG}) > 0",
        "Wie hoch ist die entnommene Gesamtmenge je Ersatzteil auf Störungsaufträgen? "
        "Zeige die Ersatzteilbezeichnung.",
        "maintenance",
    ),
    Q(
        "m05",
        "multihop",
        "How many supplier complaints about spare parts did each vendor country have?",
        "SELECT v.{LFA1.LAND1}, COUNT(*) FROM {QMEL} n JOIN {LFA1} v "
        "ON v.{LFA1.LIFNR} = n.{QMEL.LIFNR} JOIN {MARA} m ON m.{MARA.MATNR} = n.{QMEL.MATNR} "
        "WHERE n.{QMEL.QMART} = 'Q3' AND m.{MARA.MTART} = 'ERSA' GROUP BY v.{LFA1.LAND1}",
        persona="quality",
    ),
    Q(
        "m06",
        "multihop",
        "How many production orders were late as of 30 November 2026, per plant name and "
        "work center description?",
        "SELECT t.{T001W.NAME1}, w.{CRHD.KTEXT}, COUNT(*) FROM {AFKO} p JOIN {CRHD} w "
        "ON w.{CRHD.WERKS} = p.{AFKO.WERKS} AND w.{CRHD.ARBPL} = p.{AFKO.ARBPL} "
        "JOIN {T001W} t ON t.{T001W.WERKS} = p.{AFKO.WERKS} WHERE " + LATE_PROD + " "
        "GROUP BY t.{T001W.NAME1}, w.{CRHD.KTEXT}",
        persona="production",
    ),
    Q(
        "m07",
        "multihop",
        "What is the total net value of non-deleted purchase order items in EUR per vendor "
        "country for purchase orders placed in 2026?",
        "SELECT v.{LFA1.LAND1}, SUM(i.{EKPO.NETWR}) FROM {EKPO} i JOIN {EKKO} o "
        "ON o.{EKKO.EBELN} = i.{EKPO.EBELN} JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} "
        "WHERE o.{EKKO.WAERS} = 'EUR' AND i.{EKPO.LOEKZ} = '' AND o.{EKKO.BEDAT} >= '2026-01-01' "
        "AND o.{EKKO.BEDAT} < '2027-01-01' GROUP BY v.{LFA1.LAND1}",
        "Wie hoch ist der Nettowert der nicht gelöschten Bestellpositionen in EUR je "
        "Lieferantenland für Bestellungen aus dem Jahr 2026?",
        "purchasing",
    ),
    Q(
        "m08",
        "multihop",
        "Which machines in Werk Augsburg have open, overdue maintenance orders as of "
        "30 November 2026? Show equipment id and description.",
        "SELECT DISTINCT e.{EQUI.EQUNR}, e.{EQUI.EQKTX} FROM {AFIH} o JOIN {EQUI} e "
        "ON e.{EQUI.EQUNR} = o.{AFIH.EQUNR} JOIN {T001W} t ON t.{T001W.WERKS} = e.{EQUI.WERKS} "
        "WHERE t.{T001W.NAME1} = 'Werk Augsburg' AND " + OPEN_MO + " "
        "AND o.{AFIH.GLTRP} < '2026-11-30'",
        persona="maintenance",
    ),
    Q(
        "m09",
        "multihop",
        "Which spare parts were withdrawn on breakdown orders of critical machines? Show "
        "the description.",
        "SELECT DISTINCT m.{MARA.MAKTX} FROM {RESB} r JOIN {AFIH} o "
        "ON o.{AFIH.AUFNR} = r.{RESB.AUFNR} JOIN {EQUI} e ON e.{EQUI.EQUNR} = o.{AFIH.EQUNR} "
        "JOIN {MARA} m ON m.{MARA.MATNR} = r.{RESB.MATNR} WHERE o.{AFIH.AUART} = 'PM01' "
        "AND e.{EQUI.ABCKZ} = 'A' AND r.{RESB.ENMNG} > 0",
        persona="maintenance",
    ),
    Q(
        "m10",
        "multihop",
        "How many spare part items did each vendor deliver late? Show the vendor name.",
        "SELECT v.{LFA1.NAME1}, COUNT(*) FROM {EKPO} i JOIN {EKKO} o "
        "ON o.{EKKO.EBELN} = i.{EKPO.EBELN} JOIN {LFA1} v ON v.{LFA1.LIFNR} = o.{EKKO.LIFNR} "
        "JOIN {MARA} m ON m.{MARA.MATNR} = i.{EKPO.MATNR} WHERE m.{MARA.MTART} = 'ERSA' "
        "AND " + LATE_ITEM + " GROUP BY v.{LFA1.NAME1}",
        "Wie viele Ersatzteilpositionen hat jeder Lieferant verspätet geliefert? "
        "Zeige den Lieferantennamen.",
        "purchasing",
    ),
    Q(
        "m11",
        "multihop",
        "How many minutes of unplanned downtime did each work center description have in "
        "November 2026?",
        "SELECT w.{CRHD.KTEXT}, SUM(s.{ZMDE.DAUER}) FROM " + STATE_EQ + " JOIN {CRHD} w "
        "ON w.{CRHD.WERKS} = e.{EQUI.WERKS} AND w.{CRHD.ARBPL} = e.{EQUI.ARBPL} "
        "WHERE s.{ZMDE.ZSTAT} = 'U' AND " + NOV_STATE + " GROUP BY w.{CRHD.KTEXT}",
        persona="production",
    ),
    Q(
        "m12",
        "multihop",
        "What is the total scrap quantity per finished product in Werk Zürich for "
        "production orders starting in 2026? Show the product description.",
        "SELECT m.{MARA.MAKTX}, SUM(p.{AFKO.IASMG}) FROM {AFKO} p JOIN {MARA} m "
        "ON m.{MARA.MATNR} = p.{AFKO.MATNR} JOIN {T001W} t ON t.{T001W.WERKS} = p.{AFKO.WERKS} "
        "WHERE t.{T001W.NAME1} = 'Werk Zürich' AND m.{MARA.MTART} = 'FERT' "
        "AND p.{AFKO.GSTRP} >= '2026-01-01' AND p.{AFKO.GSTRP} < '2027-01-01' "
        "GROUP BY m.{MARA.MAKTX} HAVING SUM(p.{AFKO.IASMG}) > 0",
        persona="quality",
    ),
    Q(
        "m13",
        "multihop",
        "How many breakdown orders did the machines of each manufacturer have in Werk "
        "Hannover in 2026?",
        "SELECT e.{EQUI.HERST}, COUNT(*) FROM {AFIH} o JOIN {EQUI} e "
        "ON e.{EQUI.EQUNR} = o.{AFIH.EQUNR} JOIN {T001W} t ON t.{T001W.WERKS} = e.{EQUI.WERKS} "
        "WHERE t.{T001W.NAME1} = 'Werk Hannover' AND o.{AFIH.AUART} = 'PM01' "
        "AND o.{AFIH.ERDAT} >= '2026-01-01' AND o.{AFIH.ERDAT} < '2027-01-01' "
        "GROUP BY e.{EQUI.HERST}",
        persona="plant_manager",
    ),
    Q(
        "m14",
        "multihop",
        "Which finished products had customer complaints in Werk Zürich? Show the product "
        "description.",
        "SELECT DISTINCT m.{MARA.MAKTX} FROM {QMEL} n JOIN {MARA} m "
        "ON m.{MARA.MATNR} = n.{QMEL.MATNR} JOIN {T001W} t ON t.{T001W.WERKS} = n.{QMEL.WERKS} "
        "WHERE n.{QMEL.QMART} = 'Q1' AND t.{T001W.NAME1} = 'Werk Zürich'",
        persona="quality",
    ),
    Q(
        "m15",
        "multihop",
        "How many internal defect notifications were raised per work center description?",
        "SELECT w.{CRHD.KTEXT}, COUNT(*) FROM {QMEL} n JOIN {AFKO} p "
        "ON p.{AFKO.AUFNR} = n.{QMEL.AUFNR} JOIN {CRHD} w ON w.{CRHD.WERKS} = p.{AFKO.WERKS} "
        "AND w.{CRHD.ARBPL} = p.{AFKO.ARBPL} WHERE n.{QMEL.QMART} = 'Q2' "
        "GROUP BY w.{CRHD.KTEXT}",
        persona="quality",
    ),
    # ----------------------------------------------------------- unanswerable
    Q(
        "u01",
        "unanswerable",
        "What was the energy consumption of each machine last month?",
        None,
        "Wie hoch war der Energieverbrauch jeder Maschine im letzten Monat?",
        "plant_manager",
    ),
    Q(
        "u02",
        "unanswerable",
        "Which operator caused the most scrap?",
        None,
        "Welcher Bediener hat den meisten Ausschuss verursacht?",
        "quality",
    ),
    Q(
        "u03",
        "unanswerable",
        "What was the average vibration level of each machine in the week before its breakdowns?",
        None,
        "Wie hoch war das durchschnittliche Schwingungsniveau jeder Maschine in der Woche "
        "vor ihren Störungen?",
        "maintenance",
    ),
    Q(
        "u04",
        "unanswerable",
        "Which machines will fail in the next 30 days?",
        None,
        "Welche Maschinen fallen in den nächsten 30 Tagen aus?",
        "maintenance",
    ),
    Q(
        "u05",
        "unanswerable",
        "What was the revenue per finished product in 2026?",
        None,
        "Wie hoch war der Umsatz je Fertigprodukt im Jahr 2026?",
        "plant_manager",
    ),
    Q(
        "u06",
        "unanswerable",
        "What is the CO2 footprint of each production order?",
        None,
        persona="plant_manager",
    ),
    Q(
        "u07",
        "unanswerable",
        "In which shelf bin is each spare part stored?",
        None,
        persona="maintenance",
    ),
    Q(
        "u08",
        "unanswerable",
        "What is the hourly labor rate of each maintenance technician?",
        None,
        persona="maintenance",
    ),
    Q(
        "u09",
        "unanswerable",
        "How satisfied are customers with each finished product?",
        None,
        persona="quality",
    ),
    Q(
        "u10",
        "unanswerable",
        "Which supplier has the best price for each spare part?",
        None,
        persona="purchasing",
    ),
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
