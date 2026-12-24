"""Synthetic Dynamics 365 F&O data in the Azure Synapse Link incremental-folder layout.

There is no access to a real D365 F&O environment, so this module plays the role of
Azure Synapse Link: it writes CSV files into timestamped folders, one sub-folder per table::

    <root>/<yyyy-MM-ddTHH.mm.ssZ>/<table>/<table>_00001.csv

It reproduces the behaviours a real pipeline has to handle:

* every change is a new row with a higher ``versionnumber`` (append-only);
* deletes arrive as rows with ``IsDelete = True`` (hard deletes in the ERP);
* the same row can be delivered twice (re-sync of long-running transactions);
* an older version can arrive after a newer one (late, out-of-order delivery);
* two legal entities (``dataareaid``).

Simplification: CSV files carry a header row instead of a separate ``model.json``.
Pure Python (no Spark), deterministic for a given seed.
"""

from __future__ import annotations

import csv
import random
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from d365_lakehouse.tables import TABLES, TABLES_BY_NAME

BATCH_TIMESTAMPS: dict[int, datetime] = {
    1: datetime(2026, 12, 1, 6, 0, 0, tzinfo=UTC),
    2: datetime(2026, 12, 2, 6, 0, 0, tzinfo=UTC),
}
FOLDER_FORMAT = "%Y-%m-%dT%H.%M.%SZ"
COMPANIES = {"usmf": "USD", "demf": "EUR"}
_ID_NAMESPACE = uuid.UUID("6f1c2a52-6a8e-4d55-9a4a-3d65a1b0c0de")
_FIRST_RECID = 5637144576  # typical F&O RecId range

Row = dict[str, object]


@dataclass
class _Source:
    """Mutable state of the simulated ERP while batches are produced."""

    rng: random.Random
    version: int = 1_000_000
    recids: dict[str, int] = field(default_factory=lambda: {t.name: _FIRST_RECID for t in TABLES})
    current: dict[str, dict[int, Row]] = field(default_factory=lambda: {t.name: {} for t in TABLES})

    def next_version(self) -> int:
        self.version += 1
        return self.version

    def insert(self, table: str, company: str, values: Row, ts: datetime) -> Row:
        self.recids[table] += 1
        recid = self.recids[table]
        row = _row(table, recid, company, values, self.next_version(), ts)
        self.current[table][recid] = row
        return row

    def update(self, table: str, recid: int, changes: Row, ts: datetime) -> Row:
        row = {**self.current[table][recid], **changes}
        row.update(versionnumber=self.next_version(), SinkCreatedOn=ts, SinkModifiedOn=ts)
        self.current[table][recid] = row
        return row

    def delete(self, table: str, recid: int, ts: datetime) -> Row:
        old = self.current[table].pop(recid)
        spec = TABLES_BY_NAME[table]
        row: Row = {c: None for c in spec.landing_columns}
        row.update(
            Id=old["Id"],
            recid=recid,
            dataareaid=old["dataareaid"],
            IsDelete=True,
            versionnumber=self.next_version(),
            SinkCreatedOn=ts,
            SinkModifiedOn=ts,
        )
        return row


def _row(table: str, recid: int, company: str, values: Row, version: int, ts: datetime) -> Row:
    return {
        "Id": str(uuid.uuid5(_ID_NAMESPACE, f"{table}:{recid}")),
        "SinkCreatedOn": ts,
        "SinkModifiedOn": ts,
        "versionnumber": version,
        "IsDelete": False,
        "recid": recid,
        "dataareaid": company,
        **values,
    }


def _money(rng: random.Random, low: int, high: int) -> Decimal:
    return Decimal(rng.randint(low * 100, high * 100)) / 100


def _initial_load(src: _Source, ts: datetime) -> dict[str, list[Row]]:
    rng = src.rng
    out: dict[str, list[Row]] = {t.name: [] for t in TABLES}
    for company, currency in COMPANIES.items():
        prefix = company[:2].upper()
        customers = [f"{prefix}-{n:04d}" for n in range(1, 11)]
        items = [f"{prefix}-I{n:04d}" for n in range(1, 9)]
        for account in customers:
            out["custtable"].append(
                src.insert(
                    "custtable",
                    company,
                    {
                        "accountnum": account,
                        "custgroup": rng.choice(["10", "20", "30"]),
                        "currency": currency,
                        "creditmax": _money(rng, 1_000, 50_000),
                    },
                    ts,
                )
            )
        for item in items:
            out["inventtable"].append(
                src.insert(
                    "inventtable",
                    company,
                    {
                        "itemid": item,
                        "namealias": f"Item {item}",
                        "itemtype": rng.choices([0, 1, 2], weights=[7, 2, 1])[0],
                    },
                    ts,
                )
            )
        for n in range(1, 26):
            _sales_order(src, company, f"SO-{company.upper()}-{n:06d}", customers, items, ts, out)
    return out


def _sales_order(
    src: _Source,
    company: str,
    sales_id: str,
    customers: list[str],
    items: list[str],
    ts: datetime,
    out: dict[str, list[Row]],
) -> None:
    rng = src.rng
    created = datetime(2026, 11, 1, tzinfo=UTC) + timedelta(minutes=rng.randint(0, 29 * 24 * 60))
    out["salestable"].append(
        src.insert(
            "salestable",
            company,
            {
                "salesid": sales_id,
                "custaccount": rng.choice(customers),
                "salesstatus": rng.choice([1, 2, 3]),
                "createddatetime": created.replace(second=0),
            },
            ts,
        )
    )
    for line in range(1, rng.randint(1, 4) + 1):
        qty = Decimal(rng.randint(1, 20))
        price = _money(rng, 5, 500)
        out["salesline"].append(
            src.insert(
                "salesline",
                company,
                {
                    "salesid": sales_id,
                    "linenum": Decimal(line),
                    "itemid": rng.choice(items),
                    "salesqty": qty,
                    "salesprice": price,
                    "lineamount": qty * price,
                },
                ts,
            )
        )


def _incremental(src: _Source, ts: datetime) -> dict[str, list[Row]]:
    rng = src.rng
    out: dict[str, list[Row]] = {t.name: [] for t in TABLES}

    # 1) Updates: credit limit changes on four customers.
    for recid in rng.sample(sorted(src.current["custtable"]), 4):
        new_limit = _money(rng, 1_000, 80_000)
        out["custtable"].append(src.update("custtable", recid, {"creditmax": new_limit}, ts))

    # 2) Re-sync: the same change delivered twice (exact duplicate row).
    out["custtable"].append(dict(out["custtable"][-1]))

    # 3) Status changes on three sales orders; keep the old versions for step 4.
    updated = rng.sample(sorted(src.current["salestable"]), 3)
    stale = [dict(src.current["salestable"][r]) for r in updated]
    for recid in updated:
        out["salestable"].append(src.update("salestable", recid, {"salesstatus": 3}, ts))

    # 4) Late delivery: an older version arrives after the newer one; silver must ignore it.
    out["salestable"].append(stale[0])

    # 5) Hard deletes in the ERP: three sales lines removed.
    for recid in rng.sample(sorted(src.current["salesline"]), 3):
        out["salesline"].append(src.delete("salesline", recid, ts))

    # 6) New business: five new sales orders for usmf.
    customers = sorted(
        r["accountnum"] for r in src.current["custtable"].values() if r["dataareaid"] == "usmf"
    )
    items = sorted(
        r["itemid"] for r in src.current["inventtable"].values() if r["dataareaid"] == "usmf"
    )
    for n in range(26, 31):
        _sales_order(src, "usmf", f"SO-USMF-{n:06d}", customers, items, ts, out)
    return out


def generate_batches(seed: int = 365) -> dict[int, dict[str, list[Row]]]:
    """Return every batch as ``{batch: {table: rows}}``. Deterministic for a given seed."""
    src = _Source(rng=random.Random(seed))
    return {
        1: _initial_load(src, BATCH_TIMESTAMPS[1]),
        2: _incremental(src, BATCH_TIMESTAMPS[2]),
    }


def _format(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(value)


def write_batch(root: str | Path, batch: int, seed: int = 365) -> list[Path]:
    """Write one batch under ``root`` in the Synapse Link layout and return the files written.

    Idempotent: a batch folder that already exists is left untouched, so re-running the job
    never re-delivers (or rewrites) files that Auto Loader has already ingested. Files are
    written to a ``_tmp_`` folder first (ignored by Spark) and renamed at the end, so a failed
    run never leaves a half-written batch behind.
    """
    if batch not in BATCH_TIMESTAMPS:
        raise ValueError(f"batch must be one of {sorted(BATCH_TIMESTAMPS)}, got {batch}")
    name = BATCH_TIMESTAMPS[batch].strftime(FOLDER_FORMAT)
    folder = Path(root) / name
    if folder.exists():
        return []
    staging = Path(root) / f"_tmp_{name}"
    if staging.exists():
        shutil.rmtree(staging)
    written: list[str] = []
    for table, rows in generate_batches(seed)[batch].items():
        if not rows:
            continue
        columns = TABLES_BY_NAME[table].landing_columns
        relative = Path(table) / f"{table}_00001.csv"
        path = staging / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(columns)
            writer.writerows([_format(row.get(c)) for c in columns] for row in rows)
        written.append(str(relative))
    staging.rename(folder)
    return [folder / r for r in written]
