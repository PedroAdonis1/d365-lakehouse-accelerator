"""Gold: star schema for Power BI (dimensional model over the silver current state).

* ``dim_customer``, ``dim_item``, ``dim_legal_entity``, ``dim_date``
* ``fact_sales_line``: grain = one sales order line

Surrogate keys are deterministic hashes of the natural key (``xxhash64``), so the dimensions
and the fact can be rebuilt independently and still join. Gold is small, so every run is a full,
idempotent rebuild; an incremental gold is a possible next step.
"""

from __future__ import annotations

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from d365_lakehouse.tables import ITEM_TYPE, SALES_STATUS


def _label(column: str, mapping: dict[int, str]) -> F.Column:
    expr = F.create_map(*[F.lit(x) for kv in mapping.items() for x in kv])
    return F.coalesce(expr[F.col(column)], F.lit("Unknown"))


def surrogate_key(*columns: str) -> F.Column:
    return F.xxhash64(*[F.col(c) for c in columns])


def dim_legal_entity(cust: DataFrame) -> DataFrame:
    return (
        cust.select("data_area_id")
        .distinct()
        .select(surrogate_key("data_area_id").alias("legal_entity_key"), "data_area_id")
    )


def dim_customer(cust: DataFrame) -> DataFrame:
    return cust.select(
        surrogate_key("data_area_id", "account_num").alias("customer_key"),
        "account_num",
        "data_area_id",
        "cust_group",
        "currency",
        "credit_max",
    )


def dim_item(item: DataFrame) -> DataFrame:
    return item.select(
        surrogate_key("data_area_id", "item_id").alias("item_key"),
        "item_id",
        "data_area_id",
        "name_alias",
        _label("item_type", ITEM_TYPE).alias("item_type"),
    )


def fact_sales_line(header: DataFrame, line: DataFrame) -> DataFrame:
    h = header.select(
        "sales_id", "data_area_id", "cust_account", "sales_status", "created_date_time"
    )
    return line.join(h, ["sales_id", "data_area_id"], "inner").select(
        surrogate_key("data_area_id", "cust_account").alias("customer_key"),
        surrogate_key("data_area_id", "item_id").alias("item_key"),
        surrogate_key("data_area_id").alias("legal_entity_key"),
        F.date_format("created_date_time", "yyyyMMdd").cast("int").alias("order_date_key"),
        "sales_id",
        "line_num",
        _label("sales_status", SALES_STATUS).alias("sales_status"),
        "sales_qty",
        "sales_price",
        "line_amount",
    )


def dim_date(fact: DataFrame) -> DataFrame:
    """Calendar covering every month that has orders."""
    bounds = fact.select(
        F.to_date(F.min("order_date_key").cast("string"), "yyyyMMdd").alias("lo"),
        F.to_date(F.max("order_date_key").cast("string"), "yyyyMMdd").alias("hi"),
    )
    days = bounds.select(
        F.explode(
            F.sequence(F.trunc("lo", "month"), F.last_day("hi"), F.expr("interval 1 day"))
        ).alias("date")
    )
    return days.select(
        F.date_format("date", "yyyyMMdd").cast("int").alias("date_key"),
        "date",
        F.year("date").alias("year"),
        F.month("date").alias("month"),
        F.date_format("date", "MMMM").alias("month_name"),
        F.dayofmonth("date").alias("day"),
    )


def build(spark: SparkSession, catalog: str) -> None:
    """Rebuild every gold table from silver."""
    silver = f"{catalog}.silver"
    cust = spark.table(f"{silver}.custtable")
    fact = fact_sales_line(spark.table(f"{silver}.salestable"), spark.table(f"{silver}.salesline"))
    tables = {
        "dim_legal_entity": dim_legal_entity(cust),
        "dim_customer": dim_customer(cust),
        "dim_item": dim_item(spark.table(f"{silver}.inventtable")),
        "dim_date": dim_date(fact),
        "fact_sales_line": fact,
    }
    for name, df in tables.items():
        (
            df.write.mode("overwrite")
            .option("overwriteSchema", "true")
            .saveAsTable(f"{catalog}.gold.{name}")
        )
