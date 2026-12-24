"""Table contracts for the Dynamics 365 F&O tables used by the accelerator.

Column names follow what Azure Synapse Link writes for finance and operations tables:
system columns (``Id``, ``SinkCreatedOn``, ``SinkModifiedOn``, ``versionnumber``, ``IsDelete``)
plus the F&O table fields in lower case (``recid``, ``dataareaid``, ...).
Silver renames everything to ``snake_case``.
"""

from __future__ import annotations

from dataclasses import dataclass

# (landing column, silver column, Spark SQL type)
Column = tuple[str, str, str]

SYSTEM_COLUMNS: list[Column] = [
    ("Id", "id", "string"),
    ("SinkCreatedOn", "sink_created_on", "timestamp"),
    ("SinkModifiedOn", "sink_modified_on", "timestamp"),
    ("versionnumber", "version_number", "bigint"),
    ("IsDelete", "is_delete", "boolean"),
    ("recid", "rec_id", "bigint"),
    ("dataareaid", "data_area_id", "string"),
]


@dataclass(frozen=True)
class TableSpec:
    """Contract of one F&O table: its landing folder and business columns."""

    name: str  # landing folder and bronze/silver table name
    business_columns: tuple[Column, ...]

    @property
    def columns(self) -> list[Column]:
        return [*SYSTEM_COLUMNS, *self.business_columns]

    @property
    def landing_columns(self) -> list[str]:
        return [c[0] for c in self.columns]

    def ddl_schema(self) -> str:
        """Schema of the landing CSV files, as a Spark DDL string (all as landed)."""
        return ", ".join(f"`{src}` {sql_type}" for src, _, sql_type in self.columns)


CUSTTABLE = TableSpec(
    name="custtable",
    business_columns=(
        ("accountnum", "account_num", "string"),
        ("custgroup", "cust_group", "string"),
        ("currency", "currency", "string"),
        ("creditmax", "credit_max", "decimal(32,6)"),
    ),
)

INVENTTABLE = TableSpec(
    name="inventtable",
    business_columns=(
        ("itemid", "item_id", "string"),
        ("namealias", "name_alias", "string"),
        ("itemtype", "item_type", "int"),
    ),
)

SALESTABLE = TableSpec(
    name="salestable",
    business_columns=(
        ("salesid", "sales_id", "string"),
        ("custaccount", "cust_account", "string"),
        ("salesstatus", "sales_status", "int"),
        ("createddatetime", "created_date_time", "timestamp"),
    ),
)

SALESLINE = TableSpec(
    name="salesline",
    business_columns=(
        ("salesid", "sales_id", "string"),
        ("linenum", "line_num", "decimal(32,16)"),
        ("itemid", "item_id", "string"),
        ("salesqty", "sales_qty", "decimal(32,6)"),
        ("salesprice", "sales_price", "decimal(32,6)"),
        ("lineamount", "line_amount", "decimal(32,6)"),
    ),
)

TABLES: tuple[TableSpec, ...] = (CUSTTABLE, INVENTTABLE, SALESTABLE, SALESLINE)
TABLES_BY_NAME: dict[str, TableSpec] = {t.name: t for t in TABLES}

# F&O enum values (stored as integers in the source tables).
ITEM_TYPE = {0: "Item", 1: "BOM", 2: "Service"}
SALES_STATUS = {0: "None", 1: "Open order", 2: "Delivered", 3: "Invoiced", 4: "Canceled"}
