"""Bronze: incremental ingestion of the landing files with Auto Loader.

Bronze keeps every row exactly as delivered (append-only, no dedup), typed with the
table contract, plus ingestion metadata. Rows that do not fit the contract go to
``_rescued_data`` instead of failing the load or being silently dropped.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, SparkSession
from pyspark.sql import functions as F

from d365_lakehouse.tables import TableSpec

METADATA_COLUMNS = ("_ingested_at", "_source_file", "_batch_folder")


def add_ingestion_metadata(df: DataFrame, source_file: Column) -> DataFrame:
    """Add ingestion timestamp, source file and the Synapse Link batch folder it came from."""
    return (
        df.withColumn("_ingested_at", F.current_timestamp())
        .withColumn("_source_file", source_file)
        .withColumn(
            "_batch_folder",
            F.regexp_extract(source_file, r"/(\d{4}-\d{2}-\d{2}T\d{2}\.\d{2}\.\d{2}Z)/", 1),
        )
    )


def ingest_table(
    spark: SparkSession, spec: TableSpec, landing_path: str, checkpoint_root: str, catalog: str
) -> None:
    """Load new files for one table into ``<catalog>.bronze.<table>`` and stop (AvailableNow)."""
    checkpoint = f"{checkpoint_root}/bronze/{spec.name}"
    stream = (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "csv")
        .option("cloudFiles.schemaLocation", f"{checkpoint}/_schema")
        .option("header", "true")
        .option("rescuedDataColumn", "_rescued_data")
        .schema(spec.ddl_schema())
        # Only timestamped batch folders; skips in-progress `_tmp_` folders.
        .load(f"{landing_path}/[0-9]*/{spec.name}/")
    )
    (
        add_ingestion_metadata(stream, F.col("_metadata.file_path"))
        .writeStream.option("checkpointLocation", checkpoint)
        .trigger(availableNow=True)  # the only trigger mode supported on serverless
        .toTable(f"{catalog}.bronze.{spec.name}")
        .awaitTermination()
    )
