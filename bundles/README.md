# Databricks Asset Bundles

Deployment definitions (jobs, pipelines, cluster configs) for Azure Databricks, managed with
[Databricks Asset Bundles](https://learn.microsoft.com/azure/databricks/dev-tools/bundles/).

Terraform (`infra/terraform/`) provisions the platform. Bundles deploy the code and workloads that run on it.

> **Status:** not implemented yet.

## Conventions

- Targets: `dev` (default) and `prod`.
- Compute: serverless jobs only (the workspace is serverless, no classic clusters).
- The Python wheel is built from `src/d365_lakehouse` with uv.
