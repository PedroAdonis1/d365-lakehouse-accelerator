# Architecture

## Data flow

```
┌───────────────┐   Synapse Link    ┌──────────────┐        ┌──────────────────────────────┐   shortcuts   ┌──────────────────┐
│ Dynamics 365  │ ────────────────▶ │  ADLS Gen2   │ ─────▶ │ Azure Databricks             │ ────────────▶ │ Microsoft Fabric │
│ (Dataverse)   │   (Delta / CSV)   │  (landing)   │        │ bronze → silver → gold       │               │ OneLake/Power BI │
└───────────────┘                   └──────────────┘        │ governed by Unity Catalog    │               └──────────────────┘
                                                            └──────────────────────────────┘
```

## Medallion layers

| Layer | Purpose | Example |
|---|---|---|
| Bronze | Raw Dataverse tables as landed, with ingestion metadata | `d365_dev.bronze.account` |
| Silver | Cleaned, typed, deduplicated, option sets resolved | `d365_dev.silver.account` |
| Gold | Business-ready models (facts and dimensions) | `d365_dev.gold.dim_customer` |

## Governance

- Unity Catalog manages catalogs, schemas, tables, permissions and lineage.
- Storage access goes through an Azure Databricks access connector (managed identity), with no account keys.

## Cost guardrails (€30/month)

- Single-node clusters with 10-minute auto-termination.
- Job clusters instead of all-purpose clusters for scheduled workloads.
- No always-on compute.
