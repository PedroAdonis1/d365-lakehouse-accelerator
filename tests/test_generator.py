import csv
from collections import Counter

from d365_lakehouse.generator import generate_batches, write_batch
from d365_lakehouse.tables import TABLES_BY_NAME


def test_generation_is_deterministic():
    assert generate_batches(seed=1) == generate_batches(seed=1)


def test_initial_load_covers_two_legal_entities():
    batch = generate_batches()[1]
    assert {r["dataareaid"] for r in batch["custtable"]} == {"usmf", "demf"}
    assert len(batch["custtable"]) == 20
    assert not any(r["IsDelete"] for rows in batch.values() for r in rows)


def test_incremental_batch_contains_the_hard_cases():
    batches = generate_batches()
    first, second = batches[1], batches[2]

    # hard deletes in the ERP
    deletes = [r for r in second["salesline"] if r["IsDelete"]]
    assert len(deletes) == 3
    assert all(r["salesid"] is None for r in deletes)  # deleted rows carry keys only

    # exact duplicate delivery (re-sync)
    counts = Counter((r["Id"], r["versionnumber"]) for r in second["custtable"])
    assert max(counts.values()) == 2

    # late, out-of-order row: same version as in batch 1
    first_versions = {(r["Id"], r["versionnumber"]) for r in first["salestable"]}
    assert any((r["Id"], r["versionnumber"]) in first_versions for r in second["salestable"])


def test_versions_increase_for_updates():
    batches = generate_batches()
    v1 = {r["Id"]: r["versionnumber"] for r in batches[1]["custtable"]}
    updated = [r for r in batches[2]["custtable"] if r["Id"] in v1]
    assert updated and all(r["versionnumber"] > v1[r["Id"]] for r in updated)


def test_write_batch_layout_and_idempotency(tmp_path):
    files = write_batch(tmp_path, 1)
    assert {f.parent.name for f in files} == set(TABLES_BY_NAME)
    assert all(f.parent.parent.name == "2026-12-01T06.00.00Z" for f in files)
    with files[0].open() as fh:
        header = next(csv.reader(fh))
    assert header == TABLES_BY_NAME[files[0].parent.name].landing_columns
    assert write_batch(tmp_path, 1) == []  # second run does not re-deliver
    assert not list(tmp_path.glob("_tmp_*"))
