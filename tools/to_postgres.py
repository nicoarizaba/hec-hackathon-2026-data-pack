#!/usr/bin/env python3
"""Turn the mock data pack into one SQL file that loads it into a PostgreSQL database.

Each HappyRobot organization comes with its own PostgreSQL. This script reads data/ (the 17
CSV tables plus policies.json and failures.json) and writes db/load.sql, which creates any
missing pack table or column, empties every pack table and inserts every row, in one
transaction. Running load.sql again is the reset: the pack tables go back to the rows in the
CSVs, so every rehearsal starts at the mock clock. A group's own tables, views and extra
columns are left alone. A foreign key from a group's table to a pack table blocks the reset
(PostgreSQL refuses to empty a referenced table), and nothing changes.

Usage
    python tools/to_postgres.py                  (reads data/, writes db/load.sql)
    python tools/to_postgres.py --data data --out db/load.sql
    psql "$DATABASE_URL" -f db/load.sql          (load or reset)

Column types are inferred from the values: INTEGER, NUMERIC, BOOLEAN, DATE, TIMESTAMPTZ,
otherwise TEXT. Lists inside a cell (values separated by ";") stay TEXT. An empty cell becomes
NULL. The first column is the primary key when its name ends in "_id" and every value is
present and unique; COMPOSITE_KEYS covers tables keyed by two columns. FOREIGN_KEYS are the
links in DATA-DICTIONARY.md: load.sql drops them before the reset and adds them back at the
end, and this script stops if a value points at a row that does not exist. At the end, load.sql
also adds any primary key missing from a table an older load.sql created, so a re-run on an
existing database ends with the same keys as a fresh load. policies.json and
failures.json go into the table pack_documents as JSONB.

After you extend the CSVs, run tools/verify_pack.py first, then this script again.
Python 3.9 or later, standard library only.
"""
import argparse
import csv
import json
import os
import re
import sys

INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
NUM_RE = re.compile(r"^-?(0|[1-9]\d*)\.\d+$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?[+-]\d{2}:\d{2}$")
BOOLS = {"true", "false"}
INT_MAX = 2_147_483_647

# Tables keyed by more than one column (the first-column rule does not apply to them).
COMPOSITE_KEYS = {"driver_documents": ("driver_id", "document")}

# (table, column, referenced table, referenced column): the links in DATA-DICTIONARY.md.
FOREIGN_KEYS = [
    ("sites", "account_id", "accounts", "account_id"),
    ("contacts", "account_id", "accounts", "account_id"),
    ("contacts", "site_id", "sites", "site_id"),
    ("moves", "account_id", "accounts", "account_id"),
    ("moves", "origin_site_id", "sites", "site_id"),
    ("moves", "destination_site_id", "sites", "site_id"),
    ("moves", "requested_by", "contacts", "contact_id"),
    ("moves", "origin_contact_id", "contacts", "contact_id"),
    ("moves", "destination_contact_id", "contacts", "contact_id"),
    ("moves", "cancelled_by", "contacts", "contact_id"),
    ("moves", "driver_id", "drivers", "driver_id"),
    ("moves", "carrier_load_id", "carrier_loads", "load_id"),
    ("moves", "return_pair_move_id", "moves", "move_id"),
    ("offers", "move_id", "moves", "move_id"),
    ("offers", "driver_id", "drivers", "driver_id"),
    ("incidents", "move_id", "moves", "move_id"),
    ("incidents", "handoff_id", "handoffs", "handoff_id"),
    ("handoffs", "queue_id", "handoff_queues", "queue_id"),
    ("onboarding_slots", "host_queue", "handoff_queues", "queue_id"),
    ("prospect_intake", "owner_queue", "handoff_queues", "queue_id"),
    ("carrier_loads", "carrier_id", "carriers", "carrier_id"),
    ("driver_documents", "driver_id", "drivers", "driver_id"),
    ("applications", "onboarding_slot_id", "onboarding_slots", "slot_id"),
]


def infer(values):
    present = [v for v in values if v != ""]
    if not present:
        return "TEXT"
    if all(v in BOOLS for v in present):
        return "BOOLEAN"
    if all(INT_RE.match(v) and abs(int(v)) <= INT_MAX for v in present):
        return "INTEGER"
    if all(INT_RE.match(v) or NUM_RE.match(v) for v in present):
        return "NUMERIC"
    if all(DATE_RE.match(v) for v in present):
        return "DATE"
    if all(TS_RE.match(v) for v in present):
        return "TIMESTAMPTZ"
    return "TEXT"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def literal(value, kind):
    if value == "":
        return "NULL"
    if kind == "BOOLEAN":
        return "TRUE" if value == "true" else "FALSE"
    if kind in ("INTEGER", "NUMERIC"):
        return value
    return "'" + value.replace("'", "''") + "'"


def table_sql(name, header, rows):
    columns = list(zip(*rows)) if rows else [[] for _ in header]
    kinds = [infer(list(col)) for col in columns]
    first = [r[0] for r in rows]
    composite = COMPOSITE_KEYS.get(name)
    pk = (not composite and header[0].endswith("_id") and rows and all(first)
          and len(set(first)) == len(first))
    defs = []
    for i, (col, kind) in enumerate(zip(header, kinds)):
        suffix = " PRIMARY KEY" if (i == 0 and pk) else ""
        defs.append(f"  {quote_ident(col)} {kind}{suffix}")
    if composite:
        idx = [header.index(c) for c in composite]
        keys = [tuple(r[i] for i in idx) for r in rows]
        if not all(all(k) for k in keys) or len(set(keys)) != len(keys):
            sys.exit(f"{name}: {composite} is not a unique, complete key")
        defs.append("  PRIMARY KEY (" + ", ".join(quote_ident(c) for c in composite) + ")")
    create = [f"CREATE TABLE IF NOT EXISTS {quote_ident(name)} (\n" + ",\n".join(defs) + "\n);",
              f"ALTER TABLE {quote_ident(name)}\n"
              + ",\n".join(f"  ADD COLUMN IF NOT EXISTS {quote_ident(c)} {k}"
                           for c, k in zip(header, kinds))
              + ";"]
    cols = ", ".join(quote_ident(c) for c in header)
    inserts = []
    for row in rows:
        vals = ", ".join(literal(v, k) for v, k in zip(row, kinds))
        inserts.append(f"INSERT INTO {quote_ident(name)} ({cols}) VALUES ({vals});")
    key = composite or ((header[0],) if pk else ())
    return "\n".join(create), "\n".join(inserts), key


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=os.path.join(root, "data"))
    ap.add_argument("--out", default=os.path.join(root, "db", "load.sql"))
    args = ap.parse_args()

    csvs = sorted(f for f in os.listdir(args.data) if f.endswith(".csv"))
    if not csvs:
        sys.exit(f"no CSV tables in {args.data}")
    parts = ["-- Mock data pack for the HEC x HappyRobot x Draiver hackathon. Fiction only.",
             "-- Generated by tools/to_postgres.py from data/. Do not edit: change the CSVs and",
             "-- run the script again. Running this file again resets the pack tables to the",
             "-- CSVs; your own tables, views and extra columns are left alone.",
             "BEGIN;"]
    summary = []
    creates, fills, names, data, keys = [], [], [], {}, []
    for f in csvs:
        name = f[:-4]
        with open(os.path.join(args.data, f), encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader)
            rows = [r + [""] * (len(header) - len(r)) for r in reader if any(r)]
        bad = [i for i, r in enumerate(rows, 2) if len(r) != len(header)]
        if bad:
            sys.exit(f"{f}: rows {bad[:5]} have more cells than the header")
        create, inserts, key = table_sql(name, header, rows)
        creates.append(f"\n-- {name}\n{create}")
        fills.append(f"\n-- {name}: {len(rows)} rows\n{inserts}")
        names.append(name)
        data[name] = (header, rows)
        if key:
            keys.append((name, key))
        summary.append((name, len(rows)))

    fks = []
    for table, col, ref, ref_col in FOREIGN_KEYS:
        if table not in data or ref not in data:
            continue
        (h, rows), (rh, rrows) = data[table], data[ref]
        known = {r[rh.index(ref_col)] for r in rrows}
        missing = sorted({r[h.index(col)] for r in rows} - known - {""})
        if missing:
            sys.exit(f"{table}.{col}: {missing[:5]} not found in {ref}.{ref_col}")
        fks.append((table, col, ref, ref_col, quote_ident(f"fk_{table}_{col}")))

    docs = []
    for f in ("policies.json", "failures.json"):
        path = os.path.join(args.data, f)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                body = json.dumps(json.load(fh), ensure_ascii=False, separators=(",", ":"))
            docs.append((f[:-5], body))
    creates.append("\n-- pack_documents: the rules (policies) and the failure switches, as JSONB\n"
                   'CREATE TABLE IF NOT EXISTS "pack_documents" (\n  "name" TEXT PRIMARY KEY,\n  "body" JSONB\n);')
    names.append("pack_documents")
    parts.append("\n-- 1. Drop the pack foreign keys (step 4 adds them back), then create any missing")
    parts.append("--    pack table or column (a reset keeps your views and columns)")
    parts.append("\n-- foreign keys")
    parts.extend(f"ALTER TABLE IF EXISTS {quote_ident(t)} DROP CONSTRAINT IF EXISTS {n};"
                 for t, _, _, _, n in fks)
    parts.extend(creates)
    parts.append("\n-- 2. Empty every pack table")
    parts.append("TRUNCATE " + ", ".join(quote_ident(n) for n in names) + ";")
    parts.append("\n-- 3. Fill them from the CSVs")
    parts.extend(fills)
    parts.append("\n-- pack_documents")
    for name, body in docs:
        parts.append("INSERT INTO \"pack_documents\" (\"name\", \"body\") VALUES ('"
                     + name + "', '" + body.replace("'", "''") + "');")
    parts.append("\n-- 4. Primary keys missing from tables an older load.sql created, then the foreign")
    parts.append("--    keys: the links in DATA-DICTIONARY.md")
    for name, key in keys:
        cols = ", ".join(quote_ident(c) for c in key)
        parts.append("DO $$ BEGIN\n"
                     "  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE contype = 'p'"
                     f" AND conrelid = '{quote_ident(name)}'::regclass) THEN\n"
                     f"    ALTER TABLE {quote_ident(name)} ADD PRIMARY KEY ({cols});\n"
                     "  END IF;\nEND $$;")
    parts.extend(f"ALTER TABLE {quote_ident(t)} ADD CONSTRAINT {n} FOREIGN KEY ({quote_ident(c)})"
                 f" REFERENCES {quote_ident(r)} ({quote_ident(rc)});" for t, c, r, rc, n in fks)
    parts.append("\nCOMMIT;\n")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(parts))
    for name, n in summary:
        print(f"{name}: {n} rows")
    print(f"pack_documents: {len(docs)} documents")
    print(f"foreign keys: {len(fks)}")
    print(f"wrote {os.path.relpath(args.out, root)}")


if __name__ == "__main__":
    main()
