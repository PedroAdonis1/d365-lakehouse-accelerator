# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project

D365 Lakehouse Accelerator: Dynamics 365 F&O data (Azure Synapse Link layout) → ADLS Gen2 → Azure Databricks + Unity Catalog (bronze → silver → gold).
See [README.md](README.md) and [docs/architecture.md](docs/architecture.md).

## Stack

- **Python** >= 3.11, managed with **uv** (`pyproject.toml` + `uv.lock`)
- **PySpark / Delta Lake** on **Azure Databricks**
- **Unity Catalog** for governance (requires a **Premium** workspace)
- **ADLS Gen2** for storage
- **Terraform** (`azurerm`, `databricks` providers) in `infra/terraform/`
- **Databricks Asset Bundles**: `databricks.yml` + `resources/` (serverless job)
- **GitHub Actions** (OIDC) in `.github/workflows/`
- **pytest** for tests, **ruff** for lint and format

## Conventions

- Source code lives in `src/d365_lakehouse/` (src layout); tests mirror it in `tests/`.
- Medallion layers: `bronze` (raw, as landed), `silver` (cleaned, conformed), `gold` (business-ready).
- Unity Catalog naming: `<catalog>.<layer>.<entity>` in `snake_case`, e.g. `d365_dev.silver.custtable`.
- The CI service principal holds `ALL PRIVILEGES` + `MANAGE` on Unity Catalog objects; after the first apply, infrastructure changes go through CI.
- Keep transformations as pure functions over DataFrames so they can be unit tested locally.
- Commit messages follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, ...).
- Run `uv run ruff check`, `uv run ruff format` and `uv run pytest` before committing.

## Rules

### Security
- **Never commit secrets**: no keys, tokens, connection strings, `.env`, `*.tfvars` or Terraform state.
- Use Azure Key Vault / Databricks secret scopes and environment variables for credentials.
- Prefer managed identities and Unity Catalog storage credentials over account keys.

### Language
- **Code, comments, docs, commit messages and PRs: English.**
- **Explanations to the user in chat: Portuguese (pt-BR).**

### Azure budget (hard limit: €30/month)
- Do **not** create, modify or destroy Azure resources without explicit user approval.
- The workspace is **serverless** (no VNet, no NAT gateway, no fixed compute cost). Do not switch to a classic workspace: its NAT gateway alone costs ~€30/month.
- Use serverless jobs and notebooks; no always-on compute (e.g. no always-running SQL warehouses).
- A resource-group budget of €30/month with email alerts is managed in Terraform; keep it.
- Avoid paid add-ons (Private Link, premium SKUs beyond what Unity Catalog requires) unless approved.
- Before proposing new resources, state the estimated monthly cost.
