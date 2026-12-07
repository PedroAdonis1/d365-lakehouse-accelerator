# Tests

Unit tests run with pytest:

```bash
uv run pytest
```

## Conventions

- Mirror the package layout: `src/d365_lakehouse/silver/account.py` → `tests/silver/test_account.py`.
- Test transformations as pure functions over small, in-memory DataFrames.
- Tests must not depend on Azure resources or credentials.
