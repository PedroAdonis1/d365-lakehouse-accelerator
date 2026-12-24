# Tests

Unit tests run with pytest:

```bash
uv run pytest
```

## Conventions

- One test module per source module: `src/d365_lakehouse/silver.py` → `tests/test_silver.py`.
- PySpark tests need Java 17+ (`java -version`); they use a local SparkSession (see `conftest.py`).
- Test transformations as pure functions over small, in-memory DataFrames.
- Tests must not depend on Azure resources or credentials.
