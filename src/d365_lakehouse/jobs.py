"""Entry points of the Databricks job tasks (see ``[project.scripts]`` in pyproject.toml).

Each task is a small CLI so it can run as a ``python_wheel_task`` on serverless compute::

    generate --catalog d365_dev --batch 1
    bronze   --catalog d365_dev
    silver   --catalog d365_dev
    gold     --catalog d365_dev
    checks   --catalog d365_dev
"""

from __future__ import annotations

import argparse

from d365_lakehouse.tables import TABLES


def _args(with_batch: bool = False) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", required=True)
    if with_batch:
        parser.add_argument("--batch", type=int, required=True)
    return parser.parse_args()


def _spark():
    from pyspark.sql import SparkSession

    return SparkSession.builder.getOrCreate()


def landing_path(catalog: str) -> str:
    return f"/Volumes/{catalog}/landing/synapse_link"


def checkpoint_root(catalog: str) -> str:
    return f"/Volumes/{catalog}/ops/checkpoints"


def generate() -> None:
    from d365_lakehouse.generator import write_batch

    args = _args(with_batch=True)
    files = write_batch(landing_path(args.catalog), args.batch)
    print(f"batch {args.batch}: {len(files)} files written" if files else "batch already landed")


def bronze() -> None:
    from d365_lakehouse.bronze import ingest_table

    args, spark = _args(), _spark()
    for spec in TABLES:
        ingest_table(
            spark, spec, landing_path(args.catalog), checkpoint_root(args.catalog), args.catalog
        )


def silver() -> None:
    from d365_lakehouse.silver import process_table

    args, spark = _args(), _spark()
    for spec in TABLES:
        process_table(spark, spec, checkpoint_root(args.catalog), args.catalog)


def gold() -> None:
    from d365_lakehouse.gold import build

    args = _args()
    build(_spark(), args.catalog)


def checks() -> None:
    from d365_lakehouse.quality import assert_checks, run_checks

    args = _args()
    assert_checks(run_checks(_spark(), args.catalog))
