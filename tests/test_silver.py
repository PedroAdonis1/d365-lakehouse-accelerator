from datetime import datetime

from d365_lakehouse.generator import write_batch
from d365_lakehouse.silver import conform, latest_versions, silver_columns
from d365_lakehouse.tables import CUSTTABLE, SALESLINE

T1 = datetime(2026, 12, 1, 6)
T2 = datetime(2026, 12, 2, 6)


def _rows(spark, rows):
    cols = ["id", "version_number", "sink_modified_on", "is_delete", "value"]
    return spark.createDataFrame(rows, cols)


def test_latest_versions_keeps_highest_version(spark):
    df = _rows(
        spark, [("a", 1, T1, False, "old"), ("a", 2, T2, False, "new"), ("b", 1, T1, False, "b")]
    )
    out = {r.id: r.value for r in latest_versions(df).collect()}
    assert out == {"a": "new", "b": "b"}


def test_latest_versions_collapses_exact_duplicates(spark):
    df = _rows(spark, [("a", 2, T2, False, "x"), ("a", 2, T2, False, "x")])
    assert latest_versions(df).count() == 1


def test_late_older_version_does_not_win(spark):
    df = _rows(spark, [("a", 5, T2, False, "newer"), ("a", 3, T2, False, "late")])
    assert latest_versions(df).collect()[0].value == "newer"


def test_delete_is_the_latest_version(spark):
    df = _rows(spark, [("a", 1, T1, False, "row"), ("a", 2, T2, True, None)])
    row = latest_versions(df).collect()[0]
    assert row.is_delete and row.version_number == 2


def test_conform_reads_landing_files(spark, tmp_path):
    write_batch(tmp_path, 1)
    raw = (
        spark.read.option("header", "true")
        .schema(SALESLINE.ddl_schema())
        .csv(str(tmp_path / "*" / "salesline"))
    )
    df = conform(raw, SALESLINE)
    assert df.columns == [dst for _, dst, _ in SALESLINE.columns]
    assert df.filter("line_amount IS NULL OR id IS NULL").count() == 0


def test_silver_does_not_store_the_change_flag():
    assert "is_delete" not in silver_columns(CUSTTABLE)
    assert "version_number" in silver_columns(CUSTTABLE)
