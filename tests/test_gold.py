from datetime import datetime
from decimal import Decimal

from d365_lakehouse import gold
from d365_lakehouse.quality import duplicate_keys, orphan_keys


def _silver(spark):
    cust = spark.createDataFrame(
        [
            ("usmf", "US-0001", "10", "USD", Decimal("100.000000")),
            ("demf", "DE-0001", "20", "EUR", Decimal("200.000000")),
        ],
        "data_area_id string, account_num string, cust_group string, currency string, "
        "credit_max decimal(32,6)",
    )
    item = spark.createDataFrame(
        [("usmf", "US-I0001", "Item 1", 0), ("demf", "DE-I0001", "Item 2", 9)],
        "data_area_id string, item_id string, name_alias string, item_type int",
    )
    header = spark.createDataFrame(
        [
            ("SO-1", "usmf", "US-0001", 3, datetime(2026, 11, 3, 10)),
            ("SO-2", "demf", "DE-0001", 1, datetime(2026, 11, 20, 8)),
        ],
        "sales_id string, data_area_id string, cust_account string, sales_status int, "
        "created_date_time timestamp",
    )
    line = spark.createDataFrame(
        [
            ("SO-1", "usmf", Decimal(1), "US-I0001", Decimal(2), Decimal(10), Decimal(20)),
            ("SO-1", "usmf", Decimal(2), "US-I0001", Decimal(1), Decimal(5), Decimal(5)),
            ("SO-2", "demf", Decimal(1), "DE-I0001", Decimal(3), Decimal(4), Decimal(12)),
        ],
        "sales_id string, data_area_id string, line_num decimal(32,16), item_id string, "
        "sales_qty decimal(32,6), sales_price decimal(32,6), line_amount decimal(32,6)",
    )
    return cust, item, header, line


def test_star_schema_keys_join(spark):
    cust, item, header, line = _silver(spark)
    fact = gold.fact_sales_line(header, line)
    assert fact.count() == 3
    assert orphan_keys(fact, gold.dim_customer(cust), "customer_key") == 0
    assert orphan_keys(fact, gold.dim_item(item), "item_key") == 0
    assert orphan_keys(fact, gold.dim_legal_entity(cust), "legal_entity_key") == 0
    dates = gold.dim_date(fact).withColumnRenamed("date_key", "order_date_key")
    assert orphan_keys(fact, dates, "order_date_key") == 0


def test_same_natural_key_in_two_companies_gets_two_keys(spark):
    cust, *_ = _silver(spark)
    dim = gold.dim_customer(cust.union(cust.withColumn("data_area_id", gold.F.lit("frrt"))))
    assert duplicate_keys(dim, "customer_key") == 0
    assert dim.count() == 4


def test_enum_labels(spark):
    cust, item, header, line = _silver(spark)
    labels = {r.item_id: r.item_type for r in gold.dim_item(item).collect()}
    assert labels == {"US-I0001": "Item", "DE-I0001": "Unknown"}
    statuses = {r.sales_id: r.sales_status for r in gold.fact_sales_line(header, line).collect()}
    assert statuses == {"SO-1": "Invoiced", "SO-2": "Open order"}


def test_dim_date_covers_whole_months(spark):
    _, _, header, line = _silver(spark)
    dates = gold.dim_date(gold.fact_sales_line(header, line))
    assert dates.count() == 30  # November 2026
