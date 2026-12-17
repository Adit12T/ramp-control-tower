"""Synthetic factory data for a FICTIONAL product: the "TX-10 Thermal Skid".

A 10 MW-class thermal skid built from serialized subassemblies. Nothing here is
real company data. All names are prefixed SYN or are generic.

Tables
  suppliers, parts (BOM), plan (weekly build plan), units (serials),
  station_results (every test/inspection attempt), ncrs, purchase_orders,
  receipts, inventory

Usage: python -m rct.generate --seed 42
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "factory.db"
AS_OF = date(2026, 12, 14)  # data "today" (a Monday). Fixed so screenshots and tests are stable.
HISTORY_WEEKS = 26
FUTURE_WEEKS = 10

SUPPLIERS = [  # id, name, base late probability, mean days late when late, trend (+ = getting worse)
    ("S01", "SYN Castings Co.", 0.18, 6, 0.0),
    ("S02", "SYN Magnetic Bearings Ltd.", 0.10, 4, 0.0),
    ("S03", "SYN Heat Exchanger Works", 0.22, 9, 0.35),   # deteriorating: the story in the data
    ("S04", "SYN Pipe & Spool Inc.", 0.08, 3, 0.0),
    ("S05", "SYN Fastener Supply", 0.05, 2, 0.0),
    ("S06", "SYN Harness Assembly LLC", 0.15, 5, -0.10),  # improving
    ("S07", "SYN Power Electronics", 0.20, 7, 0.10),
    ("S08", "SYN Precision Machining", 0.12, 4, 0.0),
]

# part, description, supplier, qty per unit, lead time days, critical
PARTS = [
    ("IMP-1001", "Compressor impeller (AM titanium)", "S01", 2, 42, 1),
    ("VOL-1002", "Compressor volute casting", "S01", 1, 49, 1),
    ("AMB-2001", "Active magnetic bearing controller", "S02", 2, 35, 1),
    ("HXC-3001", "Printed-circuit heat exchanger core", "S03", 4, 56, 1),
    ("HXC-3002", "Gas cooler header assembly", "S03", 2, 42, 0),
    ("SPL-4001", "316L pipe spool set", "S04", 6, 21, 0),
    ("FST-5001", "A286 fastener kit", "S05", 3, 10, 0),
    ("HRN-6001", "Controls cabinet harness", "S06", 1, 28, 0),
    ("PEB-7001", "SiC inverter module", "S07", 2, 63, 1),
    ("SHF-8001", "Rotor shaft (machined)", "S08", 1, 35, 1),
]

# station, base first-pass yield, final yield ceiling, hours per attempt, defect codes
STATIONS = [
    ("SUB-COMP", "Compressor module build", 0.84, 0.95, 38, ["Impeller balance", "Seal leak", "Clearance OOT"]),
    ("SUB-AMB", "Bearing + controller integration", 0.88, 0.97, 22, ["Sensor calibration", "Firmware fault"]),
    ("SUB-HX", "Heat exchanger installation", 0.80, 0.94, 30, ["Braze leak", "Header misalignment"]),
    ("SUB-PIPE", "Piping + welding", 0.86, 0.97, 26, ["Weld porosity", "Fit-up OOT"]),
    ("FINAL-ASSY", "Final assembly", 0.90, 0.98, 44, ["Torque record missing", "Harness routing"]),
    ("PRESS-TEST", "Pressure / leak test", 0.74, 0.93, 12, ["Leak at flange", "Leak at HX braze", "Proof fail"]),
    ("RUN-TEST", "Performance run test", 0.70, 0.92, 18, ["Vibration high", "COP below spec", "Bearing trip"]),
]
DEFECT_PART = {"Impeller balance": "IMP-1001", "Braze leak": "HXC-3001", "Leak at HX braze": "HXC-3001",
               "Bearing trip": "AMB-2001", "Header misalignment": "HXC-3002", "Weld porosity": "SPL-4001",
               "Firmware fault": "AMB-2001", "COP below spec": "PEB-7001", "Vibration high": "SHF-8001"}

SCHEMA = """
CREATE TABLE suppliers (supplier_id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE parts (part_no TEXT PRIMARY KEY, description TEXT, supplier_id TEXT, qty_per_unit INT,
                    lead_time_days INT, critical INT);
CREATE TABLE plan (week_start TEXT PRIMARY KEY, planned_units INT);
CREATE TABLE units (serial TEXT PRIMARY KEY, start_date TEXT, completed_date TEXT, status TEXT, build_hours REAL);
CREATE TABLE station_results (serial TEXT, station TEXT, station_name TEXT, attempt INT, result TEXT,
                              ts TEXT, hours REAL);
CREATE TABLE ncrs (ncr_id TEXT PRIMARY KEY, serial TEXT, station TEXT, defect_code TEXT, part_no TEXT,
                   supplier_id TEXT, severity TEXT, opened TEXT, closed TEXT, disposition TEXT);
CREATE TABLE purchase_orders (po_number TEXT PRIMARY KEY, supplier_id TEXT, part_no TEXT, qty INT,
                              order_date TEXT, promise_date TEXT, confirmed_date TEXT, need_date TEXT,
                              acknowledged INT, status TEXT);
CREATE TABLE receipts (po_number TEXT, qty_received INT, received_date TEXT);
CREATE TABLE inventory (part_no TEXT PRIMARY KEY, on_hand INT);
"""


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def ramp_plan(week_idx: int) -> int:
    """S-curve ramp: 1 unit/week -> about 8 units/week."""
    return max(1, round(1 + 7 / (1 + math.exp(-(week_idx - 18) / 4.5))))


def build(seed: int = 42, db_path: Path = DB) -> dict:
    # Seeded RNG for reproducible synthetic data (not used for security).
    rng = random.Random(seed)  # nosec B311
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO suppliers VALUES (?,?)", [(s[0], s[1]) for s in SUPPLIERS])
    con.executemany("INSERT INTO parts VALUES (?,?,?,?,?,?)", PARTS)

    first_week = monday(AS_OF) - timedelta(weeks=HISTORY_WEEKS)
    weeks = [first_week + timedelta(weeks=i) for i in range(HISTORY_WEEKS + FUTURE_WEEKS)]
    plan = {w: ramp_plan(i) for i, w in enumerate(weeks)}
    con.executemany("INSERT INTO plan VALUES (?,?)", [(w.isoformat(), n) for w, n in plan.items()])

    # ---------------- units and station results (history only)
    serial_no, ncr_no = 1, 1
    units, results, ncrs = [], [], []
    for i, w in enumerate(weeks[:HISTORY_WEEKS]):
        maturity = i / HISTORY_WEEKS  # learning curve: yields and hours improve over time
        capacity = plan[w] - (1 if rng.random() < 0.45 and plan[w] > 2 else 0)  # starts fall slightly short
        for _ in range(capacity):
            serial = f"TX10-{serial_no:04d}"
            serial_no += 1
            t = w + timedelta(days=rng.randint(0, 4))
            start = t
            total_hours = 0.0
            done = True
            for st_code, st_name, fpy, ceiling, hrs, defects in STATIONS:
                p_pass = fpy + (ceiling - fpy) * maturity
                attempt = 1
                while True:
                    t = t + timedelta(days=rng.choice([1, 1, 2, 2, 3]))
                    if t > AS_OF:
                        done = False
                        break
                    h = hrs * (1.25 - 0.35 * maturity) * rng.uniform(0.85, 1.15)
                    total_hours += h
                    ok = rng.random() < p_pass or attempt >= 3
                    results.append((serial, st_code, st_name, attempt, "PASS" if ok else "FAIL", t.isoformat(),
                                    round(h, 1)))
                    if not ok:
                        code = rng.choice(defects)
                        part = DEFECT_PART.get(code)
                        sup = next((p[2] for p in PARTS if p[0] == part), None) if part else None
                        days_open = rng.randint(2, 40)
                        closed = t + timedelta(days=days_open)
                        is_open = closed > AS_OF
                        ncrs.append((f"NCR-{ncr_no:05d}", serial, st_code, code, part, sup,
                                     rng.choices(["Minor", "Major", "Critical"], [6, 3, 1])[0], t.isoformat(),
                                     None if is_open else closed.isoformat(),
                                     None if is_open else rng.choices(["Rework", "Use-as-is", "Repair", "Scrap"],
                                                                      [6, 2, 2, 1])[0]))
                        ncr_no += 1
                        t = t + timedelta(days=rng.randint(1, 3))  # rework loop
                        attempt += 1
                        continue
                    break
                if not done:
                    break
            units.append((serial, start.isoformat(), t.isoformat() if done else None,
                          "SHIPPED-READY" if done else "WIP", round(total_hours, 1)))
    con.executemany("INSERT INTO units VALUES (?,?,?,?,?)", units)
    con.executemany("INSERT INTO station_results VALUES (?,?,?,?,?,?,?)", results)
    con.executemany("INSERT INTO ncrs VALUES (?,?,?,?,?,?,?,?,?,?)", ncrs)

    # ---------------- purchasing: one PO per part per planned week, ordered lead-time ahead
    sup = {s[0]: s for s in SUPPLIERS}
    pos, rcpts = [], []
    po_no = 7_000_000
    consumed = {p[0]: 0 for p in PARTS}
    received_total = {p[0]: 0 for p in PARTS}
    for i, w in enumerate(weeks):
        need = w - timedelta(days=3)  # parts needed the Friday before the build week
        for part, _, sid, qpu, lead, _ in PARTS:
            qty = plan[w] * qpu
            order = need - timedelta(days=lead + rng.randint(0, 7))
            promise = order + timedelta(days=lead)
            _, _, p_late, mean_late, trend = sup[sid]
            # lateness probability drifts over time (trend), stronger in recent months
            p = min(0.85, max(0.02, p_late + trend * (i / len(weeks)) ** 2))
            late = rng.random() < p
            slip = max(1, round(rng.expovariate(1 / mean_late))) if late else -rng.randint(0, 3)
            acked = 0 if (late and rng.random() < 0.5) else 1
            confirmed = promise + timedelta(days=max(0, slip if (late and rng.random() < 0.6) else 0))
            arrival = promise + timedelta(days=slip)
            po_no += 1
            po = f"PO-{po_no}"
            if order > AS_OF:
                continue  # not placed yet
            if arrival <= AS_OF:
                short = rng.random() < (0.12 if late else 0.04)
                got = qty - max(1, qty // 4) if short and qty > 1 else qty
                rcpts.append((po, got, arrival.isoformat()))
                received_total[part] += got
                if got < qty and rng.random() < 0.7:  # balance arrives a few days later
                    bal_date = arrival + timedelta(days=rng.randint(3, 10))
                    if bal_date <= AS_OF:
                        rcpts.append((po, qty - got, bal_date.isoformat()))
                        received_total[part] += qty - got
                status = "CLOSED"
            else:
                status = "OPEN"
            pos.append((po, sid, part, qty, order.isoformat(), promise.isoformat(), confirmed.isoformat(),
                        need.isoformat(), acked, status))
            if w <= monday(AS_OF) - timedelta(weeks=1):
                consumed[part] += plan[w] * qpu
    # fix POs with all qty received to CLOSED, others OPEN
    con.executemany("INSERT INTO purchase_orders VALUES (?,?,?,?,?,?,?,?,?,?)", pos)
    con.executemany("INSERT INTO receipts VALUES (?,?,?)", rcpts)
    con.execute("""UPDATE purchase_orders SET status = CASE WHEN
                   (SELECT COALESCE(SUM(qty_received),0) FROM receipts r WHERE r.po_number = purchase_orders.po_number)
                   >= qty THEN 'CLOSED' ELSE 'OPEN' END""")
    # on-hand = received - consumed by builds started, plus a small safety stock
    started = {p[0]: 0 for p in PARTS}
    n_units = len(units)
    for part, _, _, qpu, _, _ in PARTS:
        started[part] = n_units * qpu
    inv = [(p[0], max(0, received_total[p[0]] - started[p[0]] + p[3] * rng.randint(0, 2))) for p in PARTS]
    con.executemany("INSERT INTO inventory VALUES (?,?)", inv)
    con.commit()
    meta = {"seed": seed, "as_of": AS_OF.isoformat(), "units": len(units), "station_results": len(results),
            "ncrs": len(ncrs), "purchase_orders": len(pos), "receipts": len(rcpts)}
    (db_path.parent / "meta.json").write_text(json.dumps(meta, indent=2))
    con.close()
    return meta


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    print(json.dumps(build(ap.parse_args().seed), indent=2))
