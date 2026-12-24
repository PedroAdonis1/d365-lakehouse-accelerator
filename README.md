# D365 Lakehouse Accelerator

[![CI](https://github.com/PedroAdonis1/d365-lakehouse-accelerator/actions/workflows/ci.yml/badge.svg)](https://github.com/PedroAdonis1/d365-lakehouse-accelerator/actions/workflows/ci.yml)
[![Deploy](https://github.com/PedroAdonis1/d365-lakehouse-accelerator/actions/workflows/deploy.yml/badge.svg)](https://github.com/PedroAdonis1/d365-lakehouse-accelerator/actions/workflows/deploy.yml)

An **Azure Databricks medallion lakehouse for Dynamics 365 Finance & Operations data**, governed by
**Unity Catalog** on **Delta Lake**, with everything deployed as code (**Terraform** +
**Databricks Asset Bundles**) through **CI/CD** (GitHub Actions, OIDC, no stored secrets).

## At a glance

```mermaid
flowchart LR
    subgraph S1["1. Code in GitHub"]
        CODE["Python transforms<br/>Terraform<br/>Asset Bundle"]
    end
    subgraph S2["2. CI/CD in GitHub Actions"]
        CI["Test and plan<br/>(every pull request)"] --> OK{"Approve"} --> CD["Deploy<br/>(every merge to main)"]
    end
    subgraph S3["3. Azure Databricks + Unity Catalog"]
        LAND["Landing<br/>D365 F and O files<br/>(Synapse Link layout)"] --> BRZ["Bronze<br/>every change,<br/>as delivered"] --> SLV["Silver<br/>current state,<br/>deletes applied"] --> GLD["Gold<br/>star schema"] --> QC["Quality<br/>checks"]
    end
    CODE --> CI
    CD --> LAND
    GLD -.-> PBI["Power BI<br/>(next step)"]

    classDef done fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef next fill:#f3f4f6,stroke:#9ca3af,color:#6b7280,stroke-dasharray:4 3
    class CODE,CI,OK,CD,LAND,BRZ,SLV,GLD,QC done
    class PBI next
```

**Green = built and running. Grey = next step.**

1. **Code.** Transformations (Python), infrastructure (Terraform) and the job (Databricks Asset
   Bundle) all live in this repository.
2. **CI/CD.** Every pull request is tested and planned; every merge to `main` is deployed after
   approval, with short-lived OIDC credentials (no stored secrets).
3. **Data.** Dynamics 365 F&O change files land in the lake; bronze keeps every change as
   delivered, silver keeps the current state (updates, hard deletes, duplicates and late rows
   handled), gold is a star schema, and quality checks fail the job if anything is inconsistent.

## The problem

Dynamics 365 F&O exports data with **Azure Synapse Link**: every change lands as a new row in
timestamped folders, hard deletes arrive as rows flagged `IsDelete = True`, the same row can be
delivered twice, and an older version can arrive after a newer one. Reports built directly on those
files double count, keep deleted records and mix legal entities. This project turns that change
feed into a **trusted current state** and a **star schema ready for Power BI**.

> **Data:** there is no access to a real D365 environment, so a generator produces **synthetic
> data in the Synapse Link incremental-folder layout** (F&O column names, `versionnumber`,
> `IsDelete`, two legal entities). Simplification: CSV files carry a header instead of a
> `model.json`. No customer data is used.

## Architecture

```mermaid
flowchart LR
    G["Synapse Link layout<br/>(synthetic generator task)"] -->|CSV, timestamped folders| L["landing.synapse_link<br/>external volume (ADLS Gen2)"]
    L -->|Auto Loader<br/>AvailableNow| B["bronze.{table}<br/>append-only Delta"]
    B -->|dedup by Id + versionnumber<br/>MERGE upsert/delete| S["silver.{table}<br/>current state"]
    S -->|full rebuild| GD["gold<br/>star schema"]
    GD --> Q["data quality checks"]
    GD -.-> PBI["Power BI"]
```

| Layer | Tables | What happens |
|---|---|---|
| Landing | volume `landing.synapse_link` | Raw CSV files exactly as the source delivers them |
| Bronze | `custtable`, `inventtable`, `salestable`, `salesline` | Auto Loader, typed with a table contract, `_rescued_data`, ingestion metadata; append-only |
| Silver | same tables | One row per live record: latest version per `Id`, deletes applied, duplicates and late rows ignored |
| Gold | `dim_customer`, `dim_item`, `dim_legal_entity`, `dim_date`, `fact_sales_line` | Star schema, sales-line grain, hash surrogate keys |
| Checks | — | Unique ids in silver, no orphan foreign keys in the fact; the job fails otherwise |

All objects live in the Unity Catalog catalog `d365_<env>` (schemas `landing`, `bronze`, `silver`,
`gold`, `ops`). The CI identity holds `ALL PRIVILEGES` and `MANAGE` on them, so changes go through
the pipeline.

## Design decisions

| Decision | Why | Alternative considered |
|---|---|---|
| Latest version per `Id` by `versionnumber`, then apply `IsDelete` | [Microsoft guidance](https://learn.microsoft.com/power-apps/maker/data-platform/export-data-lake-faq) for append-only Synapse Link data; makes duplicates and out-of-order rows harmless | Ordering by `SinkModifiedOn` only (breaks on re-syncs) |
| Silver `MERGE` guarded by `version_number` | Idempotent: re-running a batch or receiving an old row never moves a record backwards | Overwrite silver on every run |
| Auto Loader with `Trigger.AvailableNow` on serverless | [Recommended](https://learn.microsoft.com/azure/databricks/compute/serverless/streaming) incremental pattern on serverless; pay only while it runs | Continuous streaming / Lakeflow Declarative Pipelines (`AUTO CDC` would replace the hand-written MERGE; next step) |
| Gold rebuilt fully, hash surrogate keys (`xxhash64`) | Small gold; deterministic keys let dims and fact be rebuilt independently | Identity columns + incremental gold |
| Serverless workspace | No VNet/NAT gateway, no fixed compute cost ([GA](https://learn.microsoft.com/azure/databricks/admin/workspace/serverless-workspaces)) | Classic workspace (NAT gateway ≈ the whole €30 budget) |
| External volume in a sub-folder of the external location | [Databricks recommendation](https://learn.microsoft.com/azure/databricks/data-governance/unity-catalog/paths) | Volume at the external location root |
| CI identity gets `ALL PRIVILEGES` + `MANAGE` on Unity Catalog objects | The pipeline can deploy and change grants without owning objects; [`ALL PRIVILEGES` does not include `MANAGE`](https://learn.microsoft.com/azure/databricks/data-governance/unity-catalog/access-control/permissions-concepts) | Group ownership (needs an **account-level** group: [workspace-local groups can't be used in Unity Catalog](https://learn.microsoft.com/azure/databricks/admin/users-groups/workspace-local-groups)) |
| GitHub Actions with OIDC (workload identity federation), RBAC on one resource group | No long-lived secrets; least privilege | Client secret in GitHub |

## Where things live

| Piece | Where |
|---|---|
| One-time bootstrap (state storage, resource group, CI identity) | [`infra/bootstrap/`](infra/bootstrap/) |
| Azure + Databricks + Unity Catalog infrastructure | [`infra/terraform/`](infra/terraform/) |
| Job definition (serverless, 5 tasks) | [`databricks.yml`](databricks.yml), [`resources/`](resources/) |
| Transformation code (Python wheel) | [`src/d365_lakehouse/`](src/d365_lakehouse/) |
| Unit tests (local PySpark) | [`tests/`](tests/) |
| Pipelines | [`.github/workflows/`](.github/workflows/) |

## Run it

```bash
uv sync                 # Python 3.11+, Java 17+ for PySpark tests
uv run pytest           # unit tests, no Azure needed
uv run ruff check .
```

Deploying to Azure: follow [`infra/terraform/README.md`](infra/terraform/README.md) once, then:

```bash
databricks bundle deploy -t dev
databricks bundle run d365_medallion -t dev --params batch=1   # initial load
databricks bundle run d365_medallion -t dev --params batch=2   # incremental: updates, deletes, duplicates
```

## Cost

Built for a **€30/month** budget (resource-group budget with alerts at 50%, 80% and 100%).
The serverless workspace has no fixed cost; storage is under €1/month; compute is billed only while
the job runs (no schedule).

## Status

✅ **Deployed end to end through CI/CD** (GitHub Actions → `terraform apply` → `bundle deploy` →
initial and incremental batch → data quality checks).

Row counts after both batches (bronze keeps every delivered row, silver keeps the current state):

| Table | Bronze | Silver | What it proves |
|---|---:|---:|---|
| `custtable` | 25 | 20 | updates applied, duplicate re-sync row ignored |
| `inventtable` | 16 | 16 | no changes in the incremental batch |
| `salestable` | 59 | 55 | late, older version ignored (version guard) |
| `salesline` | 136 | 130 | 3 hard deletes (`IsDelete`) removed from silver |

All 9 data quality checks pass (unique ids in silver, no orphan keys in `fact_sales_line`).

The job deployed by CI (run as the GitHub Actions service principal): five serverless tasks,
initial and incremental batches, every run green.

![Databricks job graph: generate, bronze, silver, gold, checks](docs/images/job-tasks.png)

![Databricks job runs deployed by CI, all succeeded](docs/images/job-runs.png)

**Next steps:** Lakeflow Declarative Pipelines (`AUTO CDC`), SCD type 2 on customers,
incremental gold, a `prod` target.

## License

[MIT](LICENSE)
