"""Търсене и съхранение на цени за директни полети от българските летища.

Цените идват от Google Flights чрез библиотеката fast-flights.
Всеки резултат се записва в локална SQLite база (data/prices.db),
за да се трупа история и да се правят статистики.
"""
from __future__ import annotations

import re
import sqlite3
import time
from datetime import date, datetime
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).parent / "data" / "prices.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    searched_at TEXT NOT NULL,   -- кога е направено търсенето (ISO)
    origin TEXT DEFAULT 'SOF',   -- летище на тръгване
    flight_date TEXT NOT NULL,   -- дата на полета (YYYY-MM-DD)
    iata TEXT NOT NULL,          -- код на дестинацията
    airline TEXT,
    price REAL,
    currency TEXT,
    departure TEXT,
    arrival TEXT,
    duration TEXT,
    stops INTEGER
);
CREATE INDEX IF NOT EXISTS ix_prices_route ON prices(iata, flight_date);
"""

CURRENCY_SYMBOLS = {"€": "EUR", "$": "USD", "£": "GBP", "лв": "BGN", "zł": "PLN", "₺": "TRY"}


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(prices)")}
    if "origin" not in cols:  # база от по-стара версия: всичко в нея е от София
        con.execute("ALTER TABLE prices ADD COLUMN origin TEXT DEFAULT 'SOF'")
        con.commit()
    return con


def parse_price(text: str) -> tuple[float | None, str | None]:
    """'€45' -> (45.0, 'EUR');  'BGN 1,234' -> (1234.0, 'BGN')."""
    if not text:
        return None, None
    cur = None
    for sym, code in CURRENCY_SYMBOLS.items():
        if sym in text:
            cur = code
            break
    if cur is None:
        m = re.search(r"\b([A-Z]{3})\b", text)
        cur = m.group(1) if m else None
    digits = re.sub(r"[^\d.,]", "", text)
    if not digits:
        return None, cur
    # "1,234" или "1.234" като хилядни; "12,50" като десетични
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", digits):
        digits = re.sub(r"[.,]", "", digits)
    else:
        digits = digits.replace(",", ".")
    try:
        return float(digits), cur
    except ValueError:
        return None, cur


def search_route(origin: str, iata: str, flight_date: date, adults: int = 1) -> list[dict]:
    """Търси само директни полети origin -> iata за дадена дата (еднопосочно)."""
    from fast_flights import FlightData, Passengers, get_flights  # lazy import

    kwargs = dict(
        flight_data=[FlightData(date=flight_date.isoformat(), from_airport=origin, to_airport=iata)],
        trip="one-way",
        seat="economy",
        passengers=Passengers(adults=adults),
        max_stops=0,
    )
    try:
        result = get_flights(fetch_mode="common", **kwargs)
    except Exception:
        # резервен режим, ако Google върне страница за съгласие или празен отговор
        result = get_flights(fetch_mode="fallback", **kwargs)

    now = datetime.now().isoformat(timespec="seconds")
    rows = []
    for f in result.flights:
        if f.stops not in (0, "0"):
            continue
        price, cur = parse_price(f.price)
        if price is None:
            continue
        rows.append(
            dict(searched_at=now, origin=origin, flight_date=flight_date.isoformat(), iata=iata, airline=f.name,
                 price=price, currency=cur, departure=f.departure, arrival=f.arrival,
                 duration=f.duration, stops=0)
        )
    return rows


def save(rows: list[dict], con: sqlite3.Connection) -> int:
    if not rows:
        return 0
    pd.DataFrame(rows).to_sql("prices", con, if_exists="append", index=False)
    con.commit()
    return len(rows)


def scan(origin: str, pairs: list[tuple[str, date]], con: sqlite3.Connection, pause_s: float = 3.0, on_step=None) -> dict:
    """Обхожда списък (дестинация, дата) от едно летище. Пауза между заявките, за да не ни блокират."""
    stats = {"ok": 0, "empty": 0, "errors": [], "saved": 0}
    for i, (iata, d) in enumerate(pairs):
        try:
            rows = search_route(origin, iata, d)
            stats["saved"] += save(rows, con)
            stats["ok" if rows else "empty"] += 1
        except Exception as e:  # мрежа, промяна в Google и т.н.
            stats["errors"].append(f"{iata} {d}: {e.__class__.__name__}: {e}")
        if on_step:
            on_step(i + 1, len(pairs), iata, d)
        if i < len(pairs) - 1:
            time.sleep(pause_s)
    return stats


def load(con: sqlite3.Connection) -> pd.DataFrame:
    df = pd.read_sql("SELECT * FROM prices", con)
    if df.empty:
        return df
    df["flight_date"] = pd.to_datetime(df["flight_date"])
    df["searched_at"] = pd.to_datetime(df["searched_at"])
    return df


def import_csv(file, con: sqlite3.Connection) -> int:
    """Внос на собствени цени. Задължителни колони: flight_date, iata, price.
    По избор: origin (по подразбиране SOF), airline, currency, searched_at."""
    df = pd.read_csv(file)
    need = {"flight_date", "iata", "price"}
    missing = need - set(df.columns)
    if missing:
        raise ValueError(f"Липсват колони: {', '.join(sorted(missing))}")
    df["iata"] = df["iata"].str.upper().str.strip()
    df["searched_at"] = df.get("searched_at", datetime.now().isoformat(timespec="seconds"))
    df["stops"] = 0
    df["origin"] = df["origin"].str.upper().str.strip() if "origin" in df else "SOF"
    keep = ["searched_at", "origin", "flight_date", "iata", "airline", "price", "currency", "stops"]
    df = df[[c for c in keep if c in df.columns]]
    return save(df.to_dict("records"), con)
