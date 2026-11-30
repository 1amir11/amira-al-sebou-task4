"""Phase 2, step 1: read the raw pg_dump (READ-ONLY) and extract it, without a database.

Outputs:
  data/extracted/<table>.csv   one CSV per table, values exactly as in the dump (NULL -> empty)
  outputs/10_tables.csv        table, rows, columns, primary key, sequence last value
  outputs/10_columns.csv       table, column, type, nullable, default
  outputs/10_relationships.csv FK: child.column -> parent.column
  outputs/10_enums.csv         enum type -> allowed values

Run: python scripts/10_parse_dump.py   (from TASK 4/)
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "amira_training_original_invoices_fixed.sql"
EXTRACT = ROOT / "data" / "extracted"
OUT = ROOT / "outputs"
BS = "\\"

ESC = {"t": "\t", "n": "\n", "r": "\r", "b": "\b", "f": "\f", "v": "\v", BS: BS}


def unescape(field: str):
    """COPY text format: \\N is NULL, backslash escapes for tab/newline/backslash."""
    if field == BS + "N":
        return None
    if BS not in field:
        return field
    out, i = [], 0
    while i < len(field):
        ch = field[i]
        if ch == BS and i + 1 < len(field):
            out.append(ESC.get(field[i + 1], field[i + 1]))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def main():
    text = RAW.read_text(encoding="utf-8")
    lines = text.split("\n")

    # ---- schema: CREATE TABLE blocks ----
    columns, pks = [], {}
    for m in re.finditer(r"CREATE TABLE public\.(\w+) \((.*?)\n\);", text, re.S):
        table, body = m.group(1), m.group(2)
        for raw_line in body.split("\n"):
            ln = raw_line.strip().rstrip(",")
            if not ln or ln.upper().startswith("CONSTRAINT"):
                continue
            cm = re.match(r'"?(\w+)"?\s+(.+?)(\s+NOT NULL)?(\s+DEFAULT .+)?$', ln)
            if cm:
                columns.append({
                    "table": table, "column": cm.group(1),
                    "type": re.sub(r"\s+DEFAULT.*", "", cm.group(2)).replace(" NOT NULL", "").strip(),
                    "not_null": bool(cm.group(3)) or " NOT NULL" in cm.group(2),
                    "default": (cm.group(4) or "").replace("DEFAULT", "").strip(),
                })

    # ---- constraints (ALTER TABLE ... ADD CONSTRAINT) ----
    rels, uniques = [], {}
    for m in re.finditer(
        r"ALTER TABLE ONLY public\.(\w+)\s+ADD CONSTRAINT (\w+) (PRIMARY KEY|UNIQUE|FOREIGN KEY) \(([^)]*)\)"
        r"(?: REFERENCES public\.(\w+)\(([^)]*)\))?([^;]*);", text):
        table, name, kind, cols, ptab, pcols, rest = m.groups()
        if kind == "PRIMARY KEY":
            pks[table] = cols
        elif kind == "UNIQUE":
            uniques.setdefault(table, []).append(cols)
        else:
            rels.append({"child_table": table, "child_column": cols, "parent_table": ptab,
                         "parent_column": pcols, "on_delete": (re.search(r"ON DELETE (\w+(?: \w+)?)", rest) or [None, ""])[1],
                         "constraint": name})

    # ---- enums ----
    enums = [{"enum": m.group(1), "values": ", ".join(re.findall(r"'([^']*)'", m.group(2)))}
             for m in re.finditer(r"CREATE TYPE public\.(\w+) AS ENUM \((.*?)\);", text, re.S)]

    # ---- sequences: setval('public.x_id_seq', N, true) ----
    seq_last = {}
    for m in re.finditer(r"setval\('public\.(\w+)_id_seq', (\d+), (true|false)\)", text):
        seq_last[m.group(1)] = int(m.group(2)) if m.group(3) == "true" else int(m.group(2)) - 1

    # ---- data: COPY blocks ----
    EXTRACT.mkdir(parents=True, exist_ok=True)
    tables, i = [], 0
    while i < len(lines):
        m = re.match(r"COPY public\.(\w+) \((.*)\) FROM stdin;", lines[i])
        if not m:
            i += 1
            continue
        table = m.group(1)
        cols = [c.strip().strip('"') for c in m.group(2).split(",")]
        rows, i = [], i + 1
        while lines[i] != BS + ".":
            vals = [unescape(v) for v in lines[i].split("\t")]
            if len(vals) != len(cols):
                raise ValueError(f"{table} line {i + 1}: {len(vals)} values for {len(cols)} columns")
            rows.append(vals)
            i += 1
        with open(EXTRACT / f"{table}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows([["" if v is None else v for v in r] for r in rows])
        # NULL-aware copy for the profiler: keep a marker file of null positions is overkill;
        # instead we also write a parallel null mask count per column.
        tables.append({"table": table, "rows": len(rows), "n_columns": len(cols),
                       "primary_key": pks.get(table, ""), "unique": " | ".join(uniques.get(table, [])),
                       "seq_last_value": seq_last.get(table, ""),
                       "nulls_by_column": "; ".join(f"{c}={sum(r[k] is None for r in rows)}"
                                                    for k, c in enumerate(cols) if any(r[k] is None for r in rows))})
        i += 1

    OUT.mkdir(exist_ok=True)
    for name, data in [("10_tables.csv", tables), ("10_columns.csv", columns),
                       ("10_relationships.csv", rels), ("10_enums.csv", enums)]:
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            w.writerows(data)

    print(f"tables={len(tables)} rows={sum(t['rows'] for t in tables)} columns={len(columns)} "
          f"fks={len(rels)} enums={len(enums)} sequences={len(seq_last)}")


if __name__ == "__main__":
    main()
