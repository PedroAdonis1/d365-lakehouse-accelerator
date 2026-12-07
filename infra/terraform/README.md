# Infrastructure (Terraform)

Provisions the Azure and Databricks foundation of the accelerator.

> **Status:** code only. Nothing has been applied; no Azure resources exist yet.

## Resources

| Resource | Purpose |
|---|---|
| Resource group | Container for everything below |
| Consumption budget | €30/month with alerts at 50%, 80% (actual) and 100% (forecast) |
| ADLS Gen2 storage account (LRS, HNS) | `landing` container for D365 exports, `lakehouse` container for Unity Catalog |
| Databricks access connector | Managed identity with `Storage Blob Data Contributor` on the lake |
| Azure Databricks workspace (**Serverless**, Premium) | Serverless-only compute, no VNet or NAT gateway |
| Unity Catalog objects | Storage credential, external locations, catalog `d365_<env>`, schemas `bronze`/`silver`/`gold` |

## Why a serverless workspace

A classic workspace with secure cluster connectivity creates a NAT gateway that costs about €30/month even when idle, which alone exceeds the budget. Serverless workspaces have no fixed compute cost: you pay only while workloads run.

- [Create a serverless workspace](https://learn.microsoft.com/azure/databricks/admin/workspace/serverless-workspaces)
- [Secure cluster connectivity egress (NAT gateway)](https://learn.microsoft.com/azure/databricks/security/network/classic/secure-cluster-connectivity#egress-from-workspace-subnets)

## Estimated monthly cost (West Europe, dev)

| Item | Estimate |
|---|---|
| Storage (a few GB, LRS) | < €1 |
| Access connector, workspace, Unity Catalog | €0 |
| Serverless compute | pay per use (roughly €0.5–1 per hour of light workloads) |

## Usage

Prerequisites: Terraform >= 1.9, Azure CLI logged in (`az login`) with Owner or User Access Administrator on the subscription (required for the role assignment).

```bash
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # fill in real values; never commit it
terraform init
terraform plan
terraform apply      # only after reviewing the plan and cost
terraform destroy    # tear everything down when not needed
```

## Rules

- Never commit `*.tfvars`, `*.tfstate` or `.terraform/` (enforced by `.gitignore`).
- State is local for now. Move to a remote backend before sharing the environment.
