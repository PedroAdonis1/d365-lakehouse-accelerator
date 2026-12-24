# Infrastructure (Terraform)

Provisions the Azure and Databricks foundation of the accelerator.

## Resources

| Resource | Purpose |
|---|---|
| Resource group (read as `data`) | Created by `infra/bootstrap` so CI RBAC can be scoped to it |
| Consumption budget | €30/month with alerts at 50%, 80% (actual) and 100% (forecast) |
| ADLS Gen2 storage account (LRS, HNS) | `landing` container for D365 exports, `lakehouse` container for Unity Catalog |
| Databricks access connector | Managed identity with `Storage Blob Data Contributor` on the lake |
| Azure Databricks workspace (**Serverless**, Premium) | Serverless-only compute, no VNet or NAT gateway |
| Databricks identity | CI service principal, added to the workspace `admins` group |
| Unity Catalog objects | Storage credential, external locations, catalog `d365_<env>`, schemas `landing`/`bronze`/`silver`/`gold`/`ops`, volumes `landing.synapse_link` (external) and `ops.checkpoints` (managed); the CI identity has `ALL PRIVILEGES` + `MANAGE` |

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

Prerequisites: Terraform >= 1.9, Azure CLI logged in (`az login`) as Owner of the subscription.

**1. Bootstrap (once).** Creates the state storage, the environment resource group and the
GitHub Actions identity (OIDC, no secret). See [`../bootstrap/bootstrap.ps1`](../bootstrap/bootstrap.ps1).

```powershell
./infra/bootstrap/bootstrap.ps1 -StateStorageAccount <globally-unique-name>
```

**2. First apply (local, two stages).** The `databricks` provider needs the workspace to exist
before it can plan Databricks resources, so the first apply targets the workspace only.

```powershell
cd infra/terraform
cp terraform.tfvars.example terraform.tfvars   # fill in from the bootstrap output; never commit it
terraform init -backend-config="storage_account_name=<state-account>"
terraform apply -target="azapi_resource.workspace"
# Open the workspace once from the Azure portal (Launch Workspace) to become workspace admin.
terraform plan -out tfplan
terraform apply tfplan
```

**3. After that, changes go through CI/CD** (GitHub Actions, see `.github/workflows/`).

## Rules

- Never commit `*.tfvars`, `*.tfstate` or `.terraform/` (enforced by `.gitignore`).
- State lives in Azure Storage (Entra ID auth, shared keys disabled, blob-lease locking).
- The CI identity holds `ALL PRIVILEGES` + `MANAGE` on Unity Catalog objects; after the first apply, changes go through CI.
