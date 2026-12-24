"""Data quality checks that fail the job when the lakehouse is inconsistent."""

from __future__ import annotations

from dataclasses import dataclass

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from d365_lakehouse.tables import TABLES


@dataclass(frozen=True)
class CheckResult:
    name: str
    failures: int

    @property
    def passed(self) -> bool:
        return self.failures == 0


def duplicate_keys(df: DataFrame, *keys: str) -> int:
    """Number of key values that appear more than once."""
    return df.groupBy(*keys).count().filter("count > 1").count()


def orphan_keys(fact: DataFrame, dim: DataFrame, key: str) -> int:
    """Number of fact rows whose foreign key has no matching dimension row."""
    return fact.join(dim.select(key), key, "left_anti").count()


def null_count(df: DataFrame, column: str) -> int:
    return df.filter(F.col(column).isNull()).count()


def run_checks(spark: SparkSession, catalog: str) -> list[CheckResult]:
    results: list[CheckResult] = []
    for spec in TABLES:
        silver = spark.table(f"{catalog}.silver.{spec.name}")
        results.append(CheckResult(f"silver.{spec.name}: unique id", duplicate_keys(silver, "id")))
    gold = f"{catalog}.gold"
    fact = spark.table(f"{gold}.fact_sales_line")
    for dim, key in [
        ("dim_customer", "customer_key"),
        ("dim_item", "item_key"),
        ("dim_legal_entity", "legal_entity_key"),
    ]:
        results.append(
            CheckResult(
                f"gold.fact_sales_line -> {dim}",
                orphan_keys(fact, spark.table(f"{gold}.{dim}"), key),
            )
        )
    date_dim = spark.table(f"{gold}.dim_date").withColumnRenamed("date_key", "order_date_key")
    results.append(
        CheckResult(
            "gold.fact_sales_line -> dim_date", orphan_keys(fact, date_dim, "order_date_key")
        )
    )
    results.append(
        CheckResult("gold.fact_sales_line: line_amount not null", null_count(fact, "line_amount"))
    )
    return results


def assert_checks(results: list[CheckResult]) -> None:
    for r in results:
        print(f"[{'PASS' if r.passed else 'FAIL'}] {r.name} ({r.failures} failures)")
    failed = [r.name for r in results if not r.passed]
    if failed:
        raise AssertionError(f"Data quality checks failed: {failed}")
