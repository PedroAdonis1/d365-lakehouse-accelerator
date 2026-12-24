"""Silver: current state of each F&O record.

Azure Synapse Link delivers every change as a new row (append-only). Following the Microsoft
guidance, the latest version of each record is identified by ``Id`` using ``versionnumber`` and
``SinkModifiedOn``, and only then is ``IsDelete`` applied. The result is merged into a Delta
table that holds one row per live record:

* newer version, not deleted -> update
* newer version, deleted      -> delete (hard deletes in the ERP)
* new ``Id``, not deleted     -> insert
* same or older version       -> ignored (duplicates and late, out-of-order rows)
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from d365_lakehouse.tables import TableSpec


def conform(df: DataFrame, spec: TableSpec) -> DataFrame:
    """Rename landing columns to snake_case and keep only the contract columns."""
    return df.select(*[F.col(f"`{src}`").alias(dst) for src, dst, _ in spec.columns])


def latest_versions(df: DataFrame) -> DataFrame:
    """Keep one row per ``id``: the highest ``version_number`` (ties: latest sink time)."""
    window = Window.partitionBy("id").orderBy(
        F.col("version_number").desc(), F.col("sink_modified_on").desc()
    )
    return df.withColumn("_rn", F.row_number().over(window)).filter("_rn = 1").drop("_rn")


def silver_columns(spec: TableSpec) -> list[str]:
    """Columns stored in silver: everything except the ``is_delete`` change flag."""
    return [dst for _, dst, _ in spec.columns if dst != "is_delete"]


def _ensure_table(spark: SparkSession, spec: TableSpec, target: str) -> None:
    columns = ", ".join(
        f"{dst} {sql_type}" for _, dst, sql_type in spec.columns if dst != "is_delete"
    )
    spark.sql(
        f"CREATE TABLE IF NOT EXISTS {target} ({columns}) "
        "TBLPROPERTIES (delta.enableChangeDataFeed = true)"
    )


def merge_changes(spark: SparkSession, changes: DataFrame, spec: TableSpec, target: str) -> None:
    """MERGE one micro-batch of bronze rows into the silver table."""
    from delta.tables import DeltaTable  # available on Databricks; not needed for unit tests

    latest = latest_versions(conform(changes, spec))
    assignments = {c: f"s.{c}" for c in silver_columns(spec)}
    (
        DeltaTable.forName(spark, target)
        .alias("t")
        .merge(latest.alias("s"), "t.id = s.id")
        .whenMatchedDelete(condition="s.is_delete AND s.version_number > t.version_number")
        .whenMatchedUpdate(
            condition="NOT s.is_delete AND s.version_number > t.version_number", set=assignments
        )
        .whenNotMatchedInsert(condition="NOT s.is_delete", values=assignments)
        .execute()
    )


def process_table(spark: SparkSession, spec: TableSpec, checkpoint_root: str, catalog: str) -> None:
    """Stream new bronze rows into ``<catalog>.silver.<table>`` (AvailableNow + foreachBatch)."""
    target = f"{catalog}.silver.{spec.name}"
    _ensure_table(spark, spec, target)
    (
        spark.readStream.table(f"{catalog}.bronze.{spec.name}")
        # Use the micro-batch's own session: required on serverless (Spark Connect).
        .writeStream.foreachBatch(
            lambda batch, _: merge_changes(batch.sparkSession, batch, spec, target)
        )
        .option("checkpointLocation", f"{checkpoint_root}/silver/{spec.name}")
        .trigger(availableNow=True)
        .start()
        .awaitTermination()
    )
