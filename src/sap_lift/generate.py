"""Seeded row generator and SQLite writer.

Everything here is fake. The same seed gives the same rows. All money values are
multiples of 0.25, which binary floating point stores exactly, so sums do not depend on
the order a query adds rows in (the harness compares result sets by exact equality).
"""

from __future__ import annotations

import hashlib
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

from .schema import TABLES, Variant, create_table_sql, table_name

AS_OF = date(2026, 11, 30)
FIRST_ORDER_DAY = date(2025, 1, 1)
LAST_ORDER_DAY = date(2026, 11, 25)

N_VENDORS = 300
N_ORDERS = 2000
N_INVOICES = 4000

TERMS_DAYS = {"Z000": 0, "Z014": 14, "Z030": 30, "Z060": 60}

COMPANY_CODES = (
    ("1000", "Muster Werkzeugbau GmbH", "EUR"),
    ("2000", "Muster Austria GmbH", "EUR"),
    ("3000", "Muster Schweiz AG", "CHF"),
)
COMPANY_CURRENCY = {code: cur for code, _, cur in COMPANY_CODES}

PURCHASING_GROUPS = (
    ("E01", "Mechanik"),
    ("E02", "Elektrik"),
    ("E03", "Hydraulik"),
    ("E04", "Verpackung"),
    ("E05", "Rohstoffe"),
    ("E06", "Werkzeuge"),
    ("E07", "Logistik"),
    ("E08", "Verbrauchsmaterial"),
)

COUNTRY_WEIGHTS = (
    ("DE", 55),
    ("AT", 12),
    ("CH", 10),
    ("FR", 6),
    ("PL", 6),
    ("NL", 4),
    ("IT", 4),
    ("CZ", 3),
)
CITIES = {
    "DE": (
        ("München", "80"),
        ("Berlin", "10"),
        ("Hamburg", "20"),
        ("Stuttgart", "70"),
        ("Nürnberg", "90"),
        ("Köln", "50"),
        ("Leipzig", "04"),
        ("Augsburg", "86"),
        ("Dortmund", "44"),
    ),
    "AT": (("Wien", "10"), ("Graz", "80"), ("Linz", "40"), ("Salzburg", "50")),
    "CH": (("Zürich", "80"), ("Basel", "40"), ("Bern", "30"), ("Luzern", "60")),
    "FR": (("Strasbourg", "67"), ("Lyon", "69")),
    "PL": (("Wrocław", "50"), ("Poznań", "60")),
    "NL": (("Rotterdam", "30"), ("Eindhoven", "56")),
    "IT": (("Milano", "20"), ("Torino", "10")),
    "CZ": (("Praha", "11"), ("Brno", "60")),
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
    "Schwarzwald",
    "Ruhr",
    "Inn",
    "Neckar",
)
NAME_TRADE = (
    "metallbau",
    "werkzeug",
    "elektro",
    "logistik",
    "kunststoff",
    "antriebstechnik",
    "hydraulik",
    "verpackung",
    "stahlhandel",
    "maschinenbau",
    "dichtungstechnik",
    "lagertechnik",
    "pneumatik",
    "oberflächentechnik",
    "schmierstoffe",
)
NAME_FORM = (" GmbH", " AG", " KG", " GmbH & Co. KG", " e.K.", " UG")

# (short text, unit, base price)
MATERIALS = (
    ("Kugellager 6205-2RS", "ST", 4.75),
    ("Schraube M8x40 A2", "ST", 0.25),
    ("Mutter M8 A2", "ST", 0.25),
    ("Hydrauliköl HLP 46 20L", "ST", 89.5),
    ("Stahlblech S235 2mm", "KG", 1.25),
    ("Aluminiumprofil 40x40", "M", 12.75),
    ("Kabel H07RN-F 3G1,5", "M", 2.5),
    ("Dichtring NBR 30x42", "ST", 0.75),
    ("Fräser VHM 10mm", "ST", 48.25),
    ("Bohrer HSS 8,5mm", "ST", 6.5),
    ("Schmierfett Lithium 400g", "ST", 7.25),
    ("Kühlschmierstoff 20L", "ST", 64.0),
    ("Industrieschlauch DN25", "M", 9.75),
    ("Sensor induktiv M12", "ST", 22.5),
    ("Schütz 24V 16A", "ST", 31.25),
    ("Frequenzumrichter 2,2kW", "ST", 420.0),
    ("Schutzhandschuhe Gr. 9", "ST", 1.75),
    ("Stretchfolie 500mm", "ST", 8.5),
    ("Wellpappkarton 400x300", "ST", 0.75),
    ("Edelstahlrohr 30x2", "M", 18.25),
    ("Kunststoffgranulat PA6", "KG", 3.25),
    ("Messing Rundstab 20mm", "KG", 8.75),
    ("Linearführung 20mm", "ST", 75.5),
    ("Zahnriemen 5M 600", "ST", 14.25),
    ("Druckluftfilter G1/2", "ST", 38.0),
    ("Pneumatikzylinder 32x100", "ST", 54.75),
    ("Wälzlagerfett 1kg", "ST", 19.5),
    ("Spannzange ER32", "ST", 17.25),
    ("Messschieber digital 150mm", "ST", 29.75),
    ("Putztücher 10kg", "KG", 6.25),
)

RATES = {
    ("EUR", "EUR"): 1.0,
    ("CHF", "CHF"): 1.0,
    ("USD", "USD"): 1.0,
    ("USD", "EUR"): 0.92,
    ("CHF", "EUR"): 1.06,
    ("EUR", "CHF"): 0.94,
    ("USD", "CHF"): 0.88,
}

Rows = dict[str, list[tuple]]


def _q(x: float) -> float:
    """Round to the nearest 0.25."""
    return round(x * 4) / 4


def _iso(d: date) -> str:
    return d.isoformat()


def _pick_weighted(rng: random.Random, pairs: tuple[tuple[str, int], ...]) -> str:
    total = sum(w for _, w in pairs)
    roll = rng.uniform(0, total)
    upto = 0.0
    for value, weight in pairs:
        upto += weight
        if roll <= upto:
            return value
    return pairs[-1][0]


def generate_rows(seed: int = 42) -> Rows:
    rng = random.Random(seed)

    t001 = [(code, name, cur) for code, name, cur in COMPANY_CODES]
    t024 = [(code, name) for code, name in PURCHASING_GROUPS]

    # --- vendors -------------------------------------------------------------
    lfa1: list[tuple] = []
    lfb1: list[tuple] = []
    lfbk: list[tuple] = []
    used_names: set[str] = set()
    vendor_country: dict[str, str] = {}
    countries = [c for c, _ in COUNTRY_WEIGHTS]
    for i in range(N_VENDORS):
        lifnr = f"{100001 + i:010d}"
        country = _pick_weighted(rng, COUNTRY_WEIGHTS)
        vendor_country[lifnr] = country
        name = ""
        for _ in range(50):
            name = rng.choice(NAME_START) + rng.choice(NAME_TRADE) + rng.choice(NAME_FORM)
            if name not in used_names:
                break
            name = ""
        if not name:
            name = f"{rng.choice(NAME_START)}{rng.choice(NAME_TRADE)} {i}{rng.choice(NAME_FORM)}"
        used_names.add(name)
        city, plz_prefix = rng.choice(CITIES[country])
        plz = plz_prefix + f"{rng.randint(0, 999):03d}"
        if rng.random() < 0.08:
            vat = ""
        elif country == "CH":
            vat = f"CHE-{rng.randint(100, 999)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}"
        else:
            vat = f"{country}{rng.randint(10**8, 10**9 - 1)}"
        ktokk = rng.choices(("KRED", "LIEF", "CPDL"), weights=(70, 25, 5))[0]
        sperr = "X" if rng.random() < 0.06 else ""
        sperm = "X" if rng.random() < 0.05 else ""
        loevm = "X" if rng.random() < 0.04 else ""
        created = date(2020, 1, 1) + timedelta(
            days=rng.randint(0, (date(2026, 10, 31) - date(2020, 1, 1)).days)
        )
        lfa1.append(
            (lifnr, name, city, plz, country, vat, ktokk, sperr, sperm, loevm, _iso(created))
        )

        if country == "AT":
            companies = ["2000"] + (["1000"] if rng.random() < 0.3 else [])
        elif country == "CH":
            companies = ["3000"] + (["1000"] if rng.random() < 0.2 else [])
        elif country == "DE":
            companies = ["1000"] + (["2000"] if rng.random() < 0.4 else [])
        else:
            companies = [rng.choice(("1000", "2000"))]
            if rng.random() < 0.25:
                companies.append("3000")
        for bukrs in sorted(set(companies)):
            zterm = rng.choices(tuple(TERMS_DAYS), weights=(10, 25, 50, 15))[0]
            akont = "0000160000" if country == "DE" else "0000161000"
            c_sperr = "X" if rng.random() < 0.05 else ""
            zahls = rng.choices(("", "A"), weights=(94, 6))[0]
            c_loevm = "X" if (loevm == "X" and rng.random() < 0.8) or rng.random() < 0.02 else ""
            lfb1.append((lifnr, bukrs, zterm, akont, c_sperr, zahls, c_loevm))

        for _ in range(rng.choices((1, 2), weights=(75, 25))[0]):
            banks = (
                country
                if rng.random() < 0.88
                else rng.choice([c for c in countries if c != country])
            )
            lfbk.append(
                (
                    lifnr,
                    banks,
                    f"{rng.randint(10**7, 10**8 - 1)}",
                    f"{rng.randint(10**9, 10**10 - 1)}",
                )
            )
    lfbk = list({(r[0], r[3]): r for r in lfbk}.values())

    # --- orders --------------------------------------------------------------
    vendor_companies: list[tuple[str, str]] = [(r[0], r[1]) for r in lfb1]
    ekko: list[tuple] = []
    ekpo: list[tuple] = []
    order_span = (LAST_ORDER_DAY - FIRST_ORDER_DAY).days
    for i in range(N_ORDERS):
        ebeln = f"{4500000001 + i}"
        lifnr, bukrs = rng.choice(vendor_companies)
        bsart = rng.choices(("NB", "FO", "ZNB"), weights=(85, 10, 5))[0]
        bedat = FIRST_ORDER_DAY + timedelta(days=rng.randint(0, order_span))
        ekgrp = rng.choice(PURCHASING_GROUPS)[0]
        local = COMPANY_CURRENCY[bukrs]
        if rng.random() < 0.85:
            waers = local
        else:
            waers = rng.choice(("USD", "EUR") if local == "CHF" else ("USD", "CHF"))
        ekko.append((ebeln, lifnr, bukrs, bsart, _iso(bedat), ekgrp, waers))
        for p in range(rng.randint(1, 5)):
            text, unit, base = rng.choice(MATERIALS)
            qty = float(rng.choice((1, 2, 5, 10, 20, 50, 100, 250)))
            price = _q(base * rng.uniform(0.9, 1.15))
            loekz = "L" if rng.random() < 0.05 else ""
            elikz = "X" if rng.random() < 0.6 else ""
            ekpo.append(
                (ebeln, f"{(p + 1) * 10:05d}", text, qty, unit, price, qty * price, loekz, elikz)
            )

    # --- invoices and vendor items --------------------------------------------
    order_value: dict[str, float] = {}
    for r in ekpo:
        if r[7] == "":
            order_value[r[0]] = order_value.get(r[0], 0.0) + r[6]
        else:
            order_value.setdefault(r[0], 0.0)
    order_index = {r[0]: r for r in ekko}
    terms_of = {(r[0], r[1]): r[2] for r in lfb1}
    ebeln_list = [r[0] for r in ekko]

    rbkp: list[tuple] = []
    bsik: list[tuple] = []
    bsak: list[tuple] = []
    for i in range(N_INVOICES):
        ebeln = rng.choice(ebeln_list)
        _, lifnr, bukrs, _, bedat_s, _, waers = order_index[ebeln]
        bedat = date.fromisoformat(bedat_s)
        budat = min(bedat + timedelta(days=rng.randint(5, 60)), AS_OF)
        bldat = budat - timedelta(days=rng.randint(0, 5))
        base = order_value[ebeln] or 100.0
        gross = max(_q(base * rng.choice((0.25, 0.5, 0.75, 1.0))), 25.0)
        zlspr = rng.choices(("", "R", "A"), weights=(90, 7, 3))[0]
        belnr = f"{5105000001 + i}"
        gjahr = str(budat.year)
        rbkp.append(
            (belnr, gjahr, lifnr, bukrs, ebeln, _iso(bldat), _iso(budat), gross, waers, zlspr)
        )

        local = COMPANY_CURRENCY[bukrs]
        local_amount = _q(gross * RATES[(waers, local)])
        zfbdt = budat
        due = zfbdt + timedelta(days=TERMS_DAYS[terms_of[(lifnr, bukrs)]])
        p_open = 0.3 if due < AS_OF else 0.9
        if rng.random() < p_open:
            bsik.append(
                (lifnr, bukrs, belnr, gjahr, _iso(budat), _iso(zfbdt), local_amount, gross, waers)
            )
        else:
            augdt = min(due + timedelta(days=rng.randint(-5, 20)), AS_OF)
            augdt = max(augdt, budat)
            bsak.append(
                (
                    lifnr,
                    bukrs,
                    belnr,
                    gjahr,
                    _iso(budat),
                    _iso(zfbdt),
                    _iso(augdt),
                    local_amount,
                    gross,
                    waers,
                )
            )

    return {
        "T001": t001,
        "T024": t024,
        "LFA1": lfa1,
        "LFB1": lfb1,
        "LFBK": lfbk,
        "EKKO": ekko,
        "EKPO": ekpo,
        "RBKP": rbkp,
        "BSIK": bsik,
        "BSAK": bsak,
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


__all__ = ["AS_OF", "TERMS_DAYS", "content_hash", "generate_rows", "row_counts", "write_sqlite"]
