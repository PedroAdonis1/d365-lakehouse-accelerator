# Infrastructure (Terraform)

Terraform code for the Azure and Databricks resources of this accelerator:

- Resource group, ADLS Gen2 storage account and containers
- Azure Databricks workspace (Premium, required by Unity Catalog)
- Access connector (managed identity) and Unity Catalog storage credential / external locations
- Unity Catalog catalogs and schemas (`bronze`, `silver`, `gold`)

> **Status:** not implemented yet. No Azure resources have been provisioned.

## Rules

- Never commit `*.tfvars`, `*.tfstate` or `.terraform/` (enforced by `.gitignore`).
- Provide a `terraform.tfvars.example` with placeholder values only.
- Every change must respect the €30/month budget: single-node clusters, 10-minute auto-termination.
