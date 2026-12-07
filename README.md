# D365 Lakehouse Accelerator

An opinionated, low-cost accelerator for landing **Dynamics 365** data in a governed **lakehouse** on Azure and serving it through **Microsoft Fabric**.

```
Dynamics 365 ──(Synapse Link / export)──▶ ADLS Gen2 ──▶ Azure Databricks + Unity Catalog ──▶ Microsoft Fabric
                                          (landing)     (bronze → silver → gold)            (OneLake shortcuts / Power BI)
```

## Goals

- **Ingest** Dynamics 365 (Dataverse) tables exported to ADLS Gen2.
- **Transform** them with a medallion architecture (bronze, silver, gold) on Azure Databricks.
- **Govern** every table, permission and lineage with Unity Catalog.
- **Serve** curated gold data to Microsoft Fabric and Power BI without copying it.
- **Stay cheap**: designed to run on a ~€30/month Azure budget.

## Tech stack

| Layer | Technology |
|---|---|
| Source | Dynamics 365 / Dataverse (Azure Synapse Link for Dataverse) |
| Storage | Azure Data Lake Storage Gen2 |
| Processing | Azure Databricks (PySpark, Delta Lake) |
| Governance | Unity Catalog |
| Serving | Microsoft Fabric (OneLake shortcuts), Power BI |
| Infrastructure as Code | Terraform (`azurerm` + `databricks` providers) |
| Deployment | Databricks Asset Bundles |
| Python tooling | uv, pytest, ruff |

## Repository structure

```
.
├── infra/terraform/   # Azure + Databricks infrastructure (Terraform)
├── bundles/           # Databricks Asset Bundles (jobs, pipelines)
├── src/d365_lakehouse # Python package with transformation logic
├── tests/             # Unit tests (pytest)
└── docs/              # Architecture and design notes
```

## Status

🚧 **Early stage.** Only the repository scaffold exists. No Azure resources have been provisioned yet.

## Getting started

```bash
# Requires uv: https://docs.astral.sh/uv/
uv sync
uv run pytest
```

## License

[MIT](LICENSE)
