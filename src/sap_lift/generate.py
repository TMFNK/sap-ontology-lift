"""Seeded row generator and SQLite writer for the synthetic factory database.

Everything here is fake. The same seed gives the same rows. All money and quantity
values are multiples of 0.25, which binary floating point stores exactly, so sums do not
depend on the order a query adds rows in (the harness compares result sets by exact
equality).

The story: three plants of a fictional machine builder (two in Germany, one in
Switzerland). Machines report their state every day (run, setup, idle, planned stop,
unplanned stop). Unplanned stops lead to breakdown orders, a schedule of preventive
orders keeps the critical machines running, spare parts come from vendors, and defects
show up as quality notifications. A few machines are "problem machines" with many
stops or high scrap, so that ranking questions have a clear single answer.
"""

from __future__ import annotations

import hashlib
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .schema import TABLES, Variant, create_table_sql, table_name

AS_OF = date(2026, 11, 30)
STATES_FROM = date(2026, 10, 1)
STATES_TO = date(2026, 11, 29)
YEAR_START = date(2026, 1, 1)

N_EQUIPMENT = 120
N_VENDORS = 90
N_PURCHASE_ORDERS = 700
N_PRODUCTION_ORDERS = 1500
N_CUSTOMER_COMPLAINTS = 120
N_BREAKDOWNS_EARLIER = 150

PLANTS = (
    ("1000", "Werk Augsburg", "Augsburg", "DE", 45),
    ("2000", "Werk Hannover", "Hannover", "DE", 35),
    ("3000", "Werk Zürich", "Zürich", "CH", 20),
)

# (work center code, description, category). 0001 = production, 0005 = maintenance.
WORK_CENTERS = (
    ("FR-01", "Fräsen", "0001"),
    ("DR-02", "Drehen", "0001"),
    ("MO-03", "Montage", "0001"),
    ("PR-04", "Presse", "0001"),
    ("PK-05", "Verpackung", "0001"),
    ("PF-06", "Prüffeld", "0001"),
    ("IH-MEC", "Instandhaltung Mechanik", "0005"),
    ("IH-ELE", "Instandhaltung Elektrik", "0005"),
)

# type code -> (description, work centers, weight)
EQUIPMENT_TYPES = {
    "CNC": ("CNC-Bearbeitungszentrum", ("FR-01", "DR-02"), 30),
    "PRS": ("Presse", ("PR-04",), 12),
    "ROB": ("Roboterzelle", ("MO-03",), 14),
    "CNV": ("Förderband", ("MO-03", "PK-05"), 20),
    "PCK": ("Verpackungsanlage", ("PK-05",), 14),
    "TST": ("Prüfstand", ("PF-06",), 10),
}
MANUFACTURERS = (
    "Hartmann Maschinenbau",
    "Rheinwerk Automation",
    "Alpina Fertigungstechnik",
    "Nordmann Robotik",
    "Kessler Anlagenbau",
    "Brenner Pressen",
)
MODEL_PREFIX = {"CNC": "VM", "PRS": "HP", "ROB": "RZ", "CNV": "FB", "PCK": "VA", "TST": "PS"}

UNPLANNED = {
    "M01": "Mechanischer Defekt",
    "E02": "Elektrikfehler",
    "T03": "Werkzeugbruch",
    "S04": "Steuerungsfehler",
    "H05": "Hydraulik oder Pneumatik",
}
UNPLANNED_WEIGHTS = {
    "CNC": (("M01", 25), ("E02", 15), ("T03", 40), ("S04", 15), ("H05", 5)),
    "PRS": (("M01", 30), ("E02", 10), ("T03", 5), ("S04", 10), ("H05", 45)),
    "ROB": (("M01", 15), ("E02", 30), ("T03", 0), ("S04", 45), ("H05", 10)),
    "CNV": (("M01", 45), ("E02", 30), ("T03", 0), ("S04", 20), ("H05", 5)),
    "PCK": (("M01", 30), ("E02", 20), ("T03", 0), ("S04", 20), ("H05", 30)),
    "TST": (("M01", 10), ("E02", 40), ("T03", 0), ("S04", 40), ("H05", 10)),
}
IDLE_REASONS = (
    ("W01", "Material fehlt"),
    ("W02", "Bediener fehlt"),
    ("W03", "Kein Auftrag"),
    ("W04", "Warten auf Qualitätsfreigabe"),
)

# (description, unit, price, material group)
SPARE_PARTS = (
    ("Kugellager 6205-2RS", "ST", 4.75, "M110"),
    ("Kugellager 6308-ZZ", "ST", 9.5, "M110"),
    ("Linearführung 20mm", "ST", 75.5, "M110"),
    ("Spindellager 7014", "ST", 182.0, "M110"),
    ("Zahnriemen 5M 600", "ST", 14.25, "M120"),
    ("Keilriemen SPZ 1250", "ST", 11.75, "M120"),
    ("Kupplung Rotex 28", "ST", 46.5, "M120"),
    ("Schütz 24V 16A", "ST", 31.25, "E210"),
    ("Frequenzumrichter 2,2kW", "ST", 420.0, "E210"),
    ("Netzteil 24V 10A", "ST", 96.75, "E210"),
    ("Sicherung 10A träge", "ST", 0.75, "E210"),
    ("Sensor induktiv M12", "ST", 22.5, "E220"),
    ("Lichtschranke Reflex", "ST", 58.25, "E220"),
    ("Encoder 1024 Impulse", "ST", 134.0, "E220"),
    ("Näherungsschalter M18", "ST", 18.75, "E220"),
    ("SPS Eingangsmodul 16DI", "ST", 168.5, "E230"),
    ("SPS Ausgangsmodul 16DO", "ST", 172.25, "E230"),
    ("Bedienpanel 7 Zoll", "ST", 540.0, "E230"),
    ("Dichtring NBR 30x42", "ST", 0.75, "H310"),
    ("Hydraulikzylinder 50x200", "ST", 288.5, "H310"),
    ("Hydrauliköl HLP 46 20L", "ST", 89.5, "H310"),
    ("Druckluftfilter G1/2", "ST", 38.0, "H320"),
    ("Pneumatikzylinder 32x100", "ST", 54.75, "H320"),
    ("Magnetventil 5/2 24V", "ST", 42.25, "H320"),
    ("Industrieschlauch DN25", "M", 9.75, "H320"),
    ("Fräser VHM 10mm", "ST", 48.25, "W410"),
    ("Bohrer HSS 8,5mm", "ST", 6.5, "W410"),
    ("Wendeschneidplatte CNMG", "ST", 7.25, "W410"),
    ("Spannzange ER32", "ST", 17.25, "W410"),
    ("Schmierfett Lithium 400g", "ST", 7.25, "S510"),
    ("Kühlschmierstoff 20L", "ST", 64.0, "S510"),
    ("Wälzlagerfett 1kg", "ST", 19.5, "S510"),
)
SPARE_VARIANTS = (("", 1.0), (" Typ B", 1.25), (" Typ C", 1.5))

RAW_MATERIALS = (
    ("Stahlblech S235 2mm", "KG", 1.25),
    ("Stahlblech S355 4mm", "KG", 1.75),
    ("Aluminiumprofil 40x40", "M", 12.75),
    ("Edelstahlrohr 30x2", "M", 18.25),
    ("Kunststoffgranulat PA6", "KG", 3.25),
    ("Messing Rundstab 20mm", "KG", 8.75),
    ("Kupferkabel 3G1,5", "M", 2.5),
    ("Wellpappkarton 400x300", "ST", 0.75),
    ("Stretchfolie 500mm", "ST", 8.5),
    ("Lack RAL 7035 5L", "ST", 36.0),
)
SEMI_PRODUCTS = (
    "Gehäuse roh",
    "Welle gedreht",
    "Rahmen geschweißt",
    "Getriebegehäuse",
    "Schaltschrank bestückt",
    "Antriebseinheit",
    "Greifer Baugruppe",
    "Trommel Baugruppe",
)
FINISHED_PRODUCTS = (
    "Laborzentrifuge LZ",
    "Roboterzelle RZ",
    "Förderband-Modul FM",
    "Verpackungsanlage VA",
    "Prüfstand PS",
    "Pressen-Einheit PE",
)

DEFECTS = (
    ("D01", "Maßabweichung", 30),
    ("D02", "Oberflächenfehler", 25),
    ("D03", "Funktionsfehler", 20),
    ("D04", "Materialfehler", 15),
    ("D05", "Verpackungsschaden", 10),
)

COUNTRY_WEIGHTS = (("DE", 62), ("AT", 10), ("CH", 8), ("PL", 8), ("CZ", 6), ("IT", 4), ("NL", 2))
CITIES = {
    "DE": (
        "München",
        "Stuttgart",
        "Nürnberg",
        "Hannover",
        "Köln",
        "Dortmund",
        "Augsburg",
        "Leipzig",
    ),
    "AT": ("Wien", "Graz", "Linz"),
    "CH": ("Zürich", "Basel", "Bern"),
    "PL": ("Wrocław", "Poznań"),
    "CZ": ("Praha", "Brno"),
    "IT": ("Milano", "Torino"),
    "NL": ("Rotterdam", "Eindhoven"),
}
NAME_START = (
    "Alpen",
    "Rhein",
    "Nord",
    "Süd",
    "Ost",
    "West",
    "Bayern",
    "Franken",
    "Main",
    "Donau",
    "Elbe",
    "Weser",
    "Isar",
    "Spree",
    "Harz",
    "Taunus",
    "Ruhr",
    "Inn",
    "Neckar",
    "Lech",
)
NAME_TRADE = (
    "lager",
    "antriebe",
    "elektro",
    "hydraulik",
    "pneumatik",
    "werkzeug",
    "sensorik",
    "steuerungstechnik",
    "dichtungen",
    "stahlhandel",
    "kunststoff",
    "schmierstoffe",
)
NAME_FORM = (" GmbH", " AG", " KG", " GmbH & Co. KG", " e.K.")

Rows = dict[str, list[tuple]]


def _q(x: float) -> float:
    """Round to the nearest 0.25."""
    return round(x * 4) / 4


def _iso(d: date) -> str:
    return d.isoformat()


def _opt(d: date | None) -> str:
    return "" if d is None else d.isoformat()


def _pick_weighted(rng: random.Random, pairs) -> str:
    total = sum(w for _, w in pairs)
    roll = rng.uniform(0, total)
    upto = 0.0
    for value, weight in pairs:
        upto += weight
        if roll <= upto and weight > 0:
            return value
    return next(v for v, w in reversed(pairs) if w > 0)


def _rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def _status_for_closed(rng: random.Random) -> str:
    return "CLSD" if rng.random() < 0.3 else "TECO"


def _states_for_day(
    rng: random.Random, eq_type: str, day: date, unplanned_prob: float
) -> list[tuple[str, str, str, int]]:
    """Intervals (state, reason code, reason text, minutes) that add up to 1440."""
    if day.weekday() >= 5:
        if rng.random() < 0.12:
            return [("P", "", "Geplanter Stillstand", 1080), ("R", "", "", 360)]
        return [("P", "", "Geplanter Stillstand", 1440)]
    parts: list[tuple[str, str, str, int]] = [("P", "", "Geplanter Stillstand", 480)]
    budget = 960
    if rng.random() < 0.05:
        planned = rng.choice((120, 180, 240))
        parts.append(("P", "P03", "Geplante Wartung", planned))
        budget -= planned
    setup = rng.choice((0, 30, 60, 90))
    if setup:
        parts.append(("S", "C01", "Umrüsten", setup))
        budget -= setup
    idle = rng.choice((0, 0, 30, 60, 120))
    if idle:
        code, text = IDLE_REASONS[rng.randrange(len(IDLE_REASONS))]
        parts.append(("I", code, text, idle))
        budget -= idle
    if rng.random() < unplanned_prob:
        minutes = min(rng.choice((30, 60, 90, 120, 180, 240, 360)), budget)
        code = _pick_weighted(rng, UNPLANNED_WEIGHTS[eq_type])
        if minutes > 0:
            parts.append(("U", code, UNPLANNED[code], minutes))
            budget -= minutes
    if budget > 0:
        parts.append(("R", "", "", budget))
    return parts


def generate_rows(seed: int = 42) -> Rows:
    rng = random.Random(seed)

    t001w = [(w, name, city, land) for w, name, city, land, _ in PLANTS]
    plant_weights = tuple((w, wt) for w, _, _, _, wt in PLANTS)
    plant_ids = [w for w, *_ in PLANTS]

    crhd = [(w, code, text, cat) for w in plant_ids for code, text, cat in WORK_CENTERS]

    # --- equipment ----------------------------------------------------------
    type_weights = tuple((t, spec[2]) for t, spec in EQUIPMENT_TYPES.items())
    all_idx = set(range(N_EQUIPMENT))
    decommissioned_idx = set(rng.sample(sorted(all_idx), 8))
    live = all_idx - decommissioned_idx
    wrongly_flagged_idx = set(rng.sample(sorted(live), 2))
    no_wc_idx = set(rng.sample(sorted(live - wrongly_flagged_idx), 6))
    problem_idx = set(rng.sample(sorted(live), 12))
    scrap_idx = set(rng.sample(sorted(live), 10))
    flagged_decommissioned = set(sorted(decommissioned_idx)[:5])

    equi: list[tuple] = []
    eq_info: dict[str, dict] = {}
    for i in range(N_EQUIPMENT):
        equnr = f"{10000001 + i:08d}"
        eq_type = _pick_weighted(rng, type_weights)
        desc, wcs, _ = EQUIPMENT_TYPES[eq_type]
        plant = _pick_weighted(rng, plant_weights)
        wc = rng.choice(wcs)
        model = f"{MODEL_PREFIX[eq_type]}-{rng.choice((120, 200, 350, 500, 800))}"
        year = rng.randint(2008, 2025)
        commissioned = date(year, rng.randint(1, 12), rng.randint(1, 28)) + timedelta(days=30)
        decommissioned = None
        if i in decommissioned_idx:
            decommissioned = _rand_date(rng, date(2025, 1, 1), date(2026, 10, 15))
            commissioned = min(commissioned, date(2022, 12, 31))
        abc = _pick_weighted(rng, (("A", 20), ("B", 40), ("C", 40)))
        flagged = "X" if (i in flagged_decommissioned or i in wrongly_flagged_idx) else ""
        eq_info[equnr] = {
            "type": eq_type,
            "plant": plant,
            "wc": wc,
            "abc": abc,
            "commissioned": commissioned,
            "decommissioned": decommissioned,
            "unplanned_prob": 0.25 if i in problem_idx else 0.04,
            "scrap_rate": 0.07 if i in scrap_idx else 0.01,
        }
        equi.append(
            (
                equnr,
                f"{desc} {model}",
                eq_type,
                rng.choice(MANUFACTURERS),
                model,
                str(year),
                _iso(commissioned),
                _opt(decommissioned),
                plant,
                "" if i in no_wc_idx else wc,
                abc,
                flagged,
            )
        )

    # --- machine states -----------------------------------------------------
    zmde: list[tuple] = []
    unplanned_events: list[tuple[str, date, str, int]] = []
    days = [STATES_FROM + timedelta(days=k) for k in range((STATES_TO - STATES_FROM).days + 1)]
    for equnr, info in eq_info.items():
        for day in days:
            if day < info["commissioned"]:
                continue
            if info["decommissioned"] is not None and day >= info["decommissioned"]:
                continue
            intervals = _states_for_day(rng, info["type"], day, info["unplanned_prob"])
            assert sum(m for *_, m in intervals) == 1440
            for seq, (state, code, text, minutes) in enumerate(intervals, start=1):
                zmde.append((equnr, _iso(day), seq, state, code, text, minutes))
                if state == "U":
                    unplanned_events.append((equnr, day, code, minutes))

    # --- planned maintenance orders (final rows are built after the materials) ---
    maint: list[dict] = []

    def add_order(equnr, kind, created, start, finish, text, priority, hours) -> None:
        maint.append(
            {
                "equnr": equnr,
                "kind": kind,
                "created": created,
                "start": start,
                "finish": finish,
                "text": text,
                "priority": priority,
                "hours": hours,
            }
        )

    def breakdown_priority(abc: str) -> str:
        return rng.choice(("1", "2")) if abc == "A" else rng.choice(("2", "3"))

    for equnr, event_day, code, minutes in unplanned_events:
        if minutes >= 120 and rng.random() < 0.9:
            add_order(
                equnr,
                "PM01",
                event_day,
                event_day,
                event_day + timedelta(days=rng.randint(1, 3)),
                f"Störung: {UNPLANNED[code]}",
                breakdown_priority(eq_info[equnr]["abc"]),
                _q(rng.uniform(2, 40)),
            )
    for _ in range(N_BREAKDOWNS_EARLIER):
        equnr = rng.choice(sorted(eq_info))
        info = eq_info[equnr]
        if rng.random() >= (0.9 if info["unplanned_prob"] > 0.1 else 0.35):
            continue
        day = _rand_date(rng, YEAR_START, date(2026, 9, 30))
        if day < info["commissioned"]:
            continue
        if info["decommissioned"] is not None and day >= info["decommissioned"]:
            continue
        code = rng.choice(sorted(UNPLANNED))
        add_order(
            equnr,
            "PM01",
            day,
            day,
            day + timedelta(days=rng.randint(1, 3)),
            f"Störung: {UNPLANNED[code]}",
            breakdown_priority(info["abc"]),
            _q(rng.uniform(2, 40)),
        )
    interval_days = {"A": 60, "B": 90, "C": 180}
    for equnr in sorted(eq_info):
        info = eq_info[equnr]
        if info["decommissioned"] is not None and info["decommissioned"] < YEAR_START:
            continue
        step = interval_days[info["abc"]]
        when = YEAR_START + timedelta(days=rng.randint(0, step - 1))
        while when <= date(2026, 12, 31):
            if info["decommissioned"] is not None and when >= info["decommissioned"]:
                break
            if when >= info["commissioned"]:
                add_order(
                    equnr,
                    "PM02",
                    when - timedelta(days=14),
                    when,
                    when + timedelta(days=rng.randint(2, 5)),
                    "Wartung nach Plan",
                    rng.choice(("3", "4")),
                    _q(rng.uniform(1, 12)),
                )
            when += timedelta(days=step)
        if info["abc"] == "A" and rng.random() < 0.7:
            when = _rand_date(rng, date(2026, 3, 1), date(2026, 12, 15))
            add_order(
                equnr,
                "PM03",
                when - timedelta(days=21),
                when,
                when + timedelta(days=rng.randint(1, 3)),
                "Inspektion und Prüfung",
                "3",
                _q(rng.uniform(1, 6)),
            )
    maint.sort(key=lambda o: (o["created"], o["equnr"], o["kind"], o["start"]))

    # --- materials -----------------------------------------------------------
    mara: list[tuple] = []
    mat_info: dict[str, dict] = {}

    def add_material(desc: str, mtart: str, group: str, unit: str, price: float) -> None:
        matnr = f"{len(mat_info) + 1:08d}"
        created = _rand_date(rng, date(2012, 1, 1), date(2025, 6, 30))
        deleted = "X" if rng.random() < 0.04 else ""
        mat_info[matnr] = {"type": mtart, "price": price, "unit": unit}
        mara.append((matnr, desc, mtart, group, unit, _iso(created), deleted))

    for desc, unit, price, group in SPARE_PARTS:
        for suffix, factor in SPARE_VARIANTS:
            add_material(desc + suffix, "ERSA", group, unit, _q(price * factor))
    for desc, unit, price in RAW_MATERIALS:
        add_material(desc, "ROH", "R610", unit, price)
    for k, desc in enumerate(SEMI_PRODUCTS):
        for variant in ("A", "B"):
            add_material(f"{desc} {variant}", "HALB", "H700", "ST", _q(40 + 12 * k))
    for k, desc in enumerate(FINISHED_PRODUCTS):
        for variant in ("100", "200", "300"):
            add_material(f"{desc}-{variant}", "FERT", "F800", "ST", _q(900 + 350 * k))
    ersa = [m for m, v in mat_info.items() if v["type"] == "ERSA"]
    roh = [m for m, v in mat_info.items() if v["type"] == "ROH"]
    produced = [m for m, v in mat_info.items() if v["type"] in ("HALB", "FERT")]
    fert = [m for m, v in mat_info.items() if v["type"] == "FERT"]

    # --- material plant data and stock --------------------------------------
    marc: list[tuple] = []
    mard: list[tuple] = []
    marc_plants: dict[str, list[str]] = {}
    for matnr in sorted(mat_info):
        mtype = mat_info[matnr]["type"]
        external = mtype in ("ERSA", "ROH")
        for plant in plant_ids:
            if rng.random() >= (0.85 if external else 0.7):
                continue
            marc_plants.setdefault(matnr, []).append(plant)
            if mtype == "ERSA":
                reorder = float(rng.choice((2, 4, 5, 10, 20, 50)))
                safety = float(rng.choice((0, 1, 2, 5)))
                planning = rng.choice(("VB", "VB", "PD", "ND"))
            elif mtype == "ROH":
                reorder = float(rng.choice((200, 500, 1000)))
                safety = float(rng.choice((50, 100)))
                planning = "PD"
            else:
                reorder, safety, planning = 0.0, 0.0, "PD"
            marc.append(
                (
                    matnr,
                    plant,
                    reorder,
                    safety,
                    rng.choice((3, 5, 7, 10, 14, 21, 30, 45)) if external else 0,
                    planning,
                    "F" if external else "E",
                )
            )
            if mtype == "ERSA":
                locations = ("0001", "0002") if rng.random() < 0.5 else ("0002",)
            elif mtype == "FERT":
                locations = ("0003",)
            else:
                locations = ("0001",)
            low = mtype == "ERSA" and rng.random() < 0.25
            for loc in locations:
                if mtype == "ERSA":
                    qty = float(rng.randint(0, 3)) if low else reorder + rng.randint(1, 30)
                elif mtype == "ROH":
                    qty = float(rng.randint(100, 4000))
                else:
                    qty = float(rng.randint(0, 120))
                blocked = float(rng.randint(1, 5)) if rng.random() < 0.08 else 0.0
                inspect = float(rng.randint(1, 8)) if rng.random() < 0.06 else 0.0
                mard.append((matnr, plant, loc, qty, blocked, inspect))

    # --- vendors -------------------------------------------------------------
    lfa1: list[tuple] = []
    vendor_info: dict[str, dict] = {}
    used_names: set[str] = set()
    unreliable = set(rng.sample(range(N_VENDORS), 12))
    for i in range(N_VENDORS):
        lifnr = f"{100001 + i:010d}"
        country = _pick_weighted(rng, COUNTRY_WEIGHTS)
        city = rng.choice(CITIES[country])
        while True:
            name = rng.choice(NAME_START) + rng.choice(NAME_TRADE) + rng.choice(NAME_FORM)
            if name not in used_names:
                used_names.add(name)
                break
        vendor_info[lifnr] = {"country": country, "unreliable": i in unreliable}
        lfa1.append(
            (
                lifnr,
                name,
                city,
                country,
                "ONET" if rng.random() < 0.12 else "KRED",
                "X" if rng.random() < 0.05 else "",
                "X" if rng.random() < 0.04 else "",
                _iso(_rand_date(rng, date(2012, 1, 1), date(2025, 6, 30))),
            )
        )
    vendors = sorted(vendor_info)
    vendor_materials: dict[str, list[str]] = {}
    for matnr in ersa + roh:
        for v in rng.sample(vendors, 2):
            vendor_materials.setdefault(v, []).append(matnr)

    # --- purchase orders -----------------------------------------------------
    ekko: list[tuple] = []
    ekpo: list[tuple] = []
    received_items: list[tuple[str, str, date]] = []
    purchasable = sorted(vendor_materials)
    for n in range(N_PURCHASE_ORDERS):
        ebeln = f"{4500000001 + n:010d}"
        lifnr = rng.choice(purchasable)
        country = vendor_info[lifnr]["country"]
        order_date = _rand_date(rng, date(2025, 1, 1), date(2026, 11, 25))
        currency = "CHF" if country == "CH" and rng.random() < 0.6 else "EUR"
        if rng.random() < 0.03:
            currency = "USD"
        mats = vendor_materials[lifnr]
        picked = rng.sample(mats, min(len(mats), rng.randint(1, 4)))
        group = "E01" if mat_info[picked[0]]["type"] == "ERSA" else "E02"
        ekko.append(
            (
                ebeln,
                lifnr,
                "FO" if rng.random() < 0.05 else "NB",
                _iso(order_date),
                group,
                currency,
            )
        )
        for k, matnr in enumerate(picked, start=1):
            info = mat_info[matnr]
            plant = rng.choice(marc_plants.get(matnr) or plant_ids)
            if info["type"] == "ERSA":
                qty = float(rng.choice((1, 2, 5, 10, 20, 50)))
            else:
                qty = float(rng.choice((200, 500, 1000, 2000)))
            price = _q(info["price"] * rng.choice((0.9, 1.0, 1.0, 1.1)))
            promised = order_date + timedelta(days=rng.choice((5, 7, 10, 14, 21, 30)))
            if vendor_info[lifnr]["unreliable"]:
                delay = rng.randint(2, 15)
            else:
                delay = rng.randint(-2, 2) if rng.random() < 0.9 else rng.randint(3, 8)
            received = promised + timedelta(days=delay)
            deleted = rng.random() < 0.02
            delivered = received <= AS_OF and not deleted
            if delivered and promised < AS_OF - timedelta(days=20) and rng.random() < 0.03:
                delivered = False
            ekpo.append(
                (
                    ebeln,
                    f"{k * 10:05d}",
                    matnr,
                    plant,
                    qty,
                    info["unit"],
                    price,
                    qty * price,
                    _iso(promised),
                    _iso(received) if delivered else "",
                    "L" if deleted else "",
                    "X" if delivered else "",
                )
            )
            if delivered:
                received_items.append((lifnr, matnr, received))

    # --- maintenance orders: final rows and spare-part reservations ----------
    afih: list[tuple] = []
    resb: list[tuple] = []
    parts_per_kind = {"PM01": (0, 4), "PM02": (0, 3), "PM03": (0, 1)}
    for n, o in enumerate(maint):
        aufnr = f"{400000001 + n:010d}"
        finish = o["finish"]
        plant = eq_info[o["equnr"]]["plant"]
        recent_breakdown = o["kind"] == "PM01" and o["created"] >= AS_OF - timedelta(days=10)
        done: date | None = None
        if o["start"] > AS_OF:
            status, hours = "CRTD", 0.0
        elif recent_breakdown and rng.random() < 0.5:
            status, hours = "REL", _q(o["hours"] * rng.random())
        elif finish < AS_OF - timedelta(days=5) and rng.random() < 0.08:
            status, hours = "REL", _q(o["hours"] * rng.random())
        elif finish > AS_OF:
            status, hours = "REL", _q(o["hours"] * 0.3)
        else:
            delay = rng.randint(0, 20) if rng.random() < 0.2 else rng.randint(-1, 2)
            done = max(min(finish + timedelta(days=delay), AS_OF), o["start"])
            status, hours = _status_for_closed(rng), o["hours"]
        parts_cost = 0.0
        lo, hi = parts_per_kind[o["kind"]]
        for pos, matnr in enumerate(rng.sample(ersa, rng.randint(lo, hi)), start=1):
            if status == "CRTD":
                need, taken = float(rng.choice((1, 2))), 0.0
            else:
                need = float(rng.choice((1, 1, 2, 4)))
                taken = need if done is not None else float(rng.randint(0, int(need)))
            parts_cost += taken * mat_info[matnr]["price"]
            resb.append((aufnr, f"{pos * 10:04d}", matnr, plant, need, taken))
        afih.append(
            (
                aufnr,
                o["equnr"],
                o["kind"],
                o["text"],
                o["priority"],
                _iso(o["created"]),
                _iso(o["start"]),
                _iso(finish),
                _opt(done),
                status,
                hours,
                _q(hours * 68 + parts_cost),
            )
        )

    # --- production orders ---------------------------------------------------
    prod_equipment: dict[str, list[str]] = {w: [] for w in plant_ids}
    for equnr in sorted(eq_info):
        prod_equipment[eq_info[equnr]["plant"]].append(equnr)
    afko: list[tuple] = []
    scrap_orders: list[tuple[str, str, str, date]] = []
    for n in range(N_PRODUCTION_ORDERS):
        aufnr = f"{100000001 + n:010d}"
        start = _rand_date(rng, YEAR_START, date(2026, 12, 20))
        matnr = rng.choice(produced)
        plant = _pick_weighted(rng, plant_weights)
        candidates = [
            e
            for e in prod_equipment[plant]
            if eq_info[e]["commissioned"] <= start
            and (eq_info[e]["decommissioned"] is None or eq_info[e]["decommissioned"] > start)
        ]
        if not candidates:
            candidates = [e for e in prod_equipment[plant] if eq_info[e]["decommissioned"] is None]
        equnr = rng.choice(candidates)
        wc = eq_info[equnr]["wc"]
        unit = mat_info[matnr]["unit"]
        planned = float(rng.randint(10, 400))
        finish_plan = start + timedelta(days=rng.randint(3, 14))
        scrap_rate = eq_info[equnr]["scrap_rate"]
        if finish_plan < AS_OF - timedelta(days=2) and rng.random() > 0.04:
            delay = rng.randint(-2, 10) if rng.random() < 0.3 else rng.randint(-2, 1)
            actual = max(min(finish_plan + timedelta(days=delay), AS_OF), start)
            scrap = float(round(planned * scrap_rate * rng.uniform(0.3, 1.7)))
            if scrap > 0:
                scrap_orders.append((aufnr, matnr, plant, actual))
            row = (planned - scrap, scrap, _iso(actual), _status_for_closed(rng))
        elif start <= AS_OF:
            row = (float(int(planned * rng.random() * 0.5)), 0.0, "", "REL")
        else:
            row = (0.0, 0.0, "", "CRTD")
        delivered, scrap, actual_iso, status = row
        afko.append(
            (
                aufnr,
                matnr,
                plant,
                wc,
                equnr,
                planned,
                delivered,
                scrap,
                unit,
                _iso(start),
                _iso(finish_plan),
                actual_iso,
                status,
            )
        )

    # --- quality notifications ----------------------------------------------
    defect_pairs = tuple((c, w) for c, _, w in DEFECTS)
    defect_text = {c: t for c, t, _ in DEFECTS}
    entries: list[tuple] = []
    for aufnr, matnr, plant, finished in rng.sample(scrap_orders, min(len(scrap_orders), 220)):
        entries.append(("Q2", matnr, plant, "", aufnr, finished))
    for lifnr, matnr, received in rng.sample(received_items, min(len(received_items), 90)):
        plant = rng.choice(marc_plants.get(matnr) or plant_ids)
        noted = min(received + timedelta(days=rng.randint(1, 5)), AS_OF)
        entries.append(("Q3", matnr, plant, lifnr, "", noted))
    for _ in range(N_CUSTOMER_COMPLAINTS):
        matnr = rng.choice(fert)
        plant = _pick_weighted(rng, plant_weights)
        entries.append(("Q1", matnr, plant, "", "", _rand_date(rng, YEAR_START, AS_OF)))
    entries.sort(key=lambda e: (e[5], e[0], e[1], e[2], e[3], e[4]))
    qmel: list[tuple] = []
    for n, (qmart, matnr, plant, lifnr, aufnr, qmdat) in enumerate(entries):
        fecod = _pick_weighted(rng, defect_pairs)
        closed: date | None = None
        if qmdat < AS_OF - timedelta(days=45) or rng.random() < 0.4:
            closed = min(qmdat + timedelta(days=rng.randint(3, 40)), AS_OF)
            if qmdat >= AS_OF - timedelta(days=10) and rng.random() < 0.7:
                closed = None
        qmel.append(
            (
                f"{300000001 + n:012d}",
                qmart,
                matnr,
                plant,
                lifnr,
                aufnr,
                _iso(qmdat),
                fecod,
                defect_text[fecod],
                rng.randint(1, 50),
                _opt(closed),
            )
        )

    return {
        "T001W": t001w,
        "CRHD": crhd,
        "EQUI": equi,
        "ZMDE": zmde,
        "AFIH": afih,
        "RESB": resb,
        "AFKO": afko,
        "QMEL": qmel,
        "MARA": mara,
        "MARC": marc,
        "MARD": mard,
        "LFA1": lfa1,
        "EKKO": ekko,
        "EKPO": ekpo,
    }


def write_sqlite(rows: Rows, path: Path, variant: Variant, declare_fks: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(str(path))
    try:
        for table in TABLES:
            conn.execute(create_table_sql(table, variant, declare_fks))
        for table in TABLES:
            marks = ", ".join("?" for _ in table.columns)
            conn.executemany(
                f"INSERT INTO {table_name(table.tech, variant)} VALUES ({marks})", rows[table.tech]
            )
        conn.commit()
    finally:
        conn.close()


def content_hash(path: Path) -> str:
    """SHA-256 of the logical content (SQL dump), not of the file bytes."""
    conn = sqlite3.connect(str(path))
    try:
        digest = hashlib.sha256()
        for line in conn.iterdump():
            digest.update(line.encode("utf-8"))
            digest.update(b"\n")
    finally:
        conn.close()
    return digest.hexdigest()


def row_counts(rows: Rows) -> dict[str, int]:
    return {t.tech: len(rows[t.tech]) for t in TABLES}


__all__ = ["AS_OF", "content_hash", "generate_rows", "row_counts", "write_sqlite"]
