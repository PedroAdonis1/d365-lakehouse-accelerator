locals {
  name = "${var.prefix}-${var.environment}"
  tags = merge(
    {
      project     = "d365-lakehouse-accelerator"
      environment = var.environment
      managed_by  = "terraform"
    },
    var.tags,
  )
}

# The resource group is created by infra/bootstrap so the CI identity can be
# granted RBAC on this resource group only (least privilege), not the subscription.
data "azurerm_resource_group" "this" {
  name = var.resource_group_name
}

# --- Cost guardrail -----------------------------------------------------------

resource "azurerm_consumption_budget_resource_group" "this" {
  name              = "budget-${local.name}"
  resource_group_id = data.azurerm_resource_group.this.id
  amount            = var.monthly_budget_eur
  time_grain        = "Monthly"

  time_period {
    start_date = var.budget_start_date
  }

  notification {
    enabled        = true
    threshold      = 50
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Actual"
    contact_emails = var.budget_alert_emails
  }

  notification {
    enabled        = true
    threshold      = 80
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Actual"
    contact_emails = var.budget_alert_emails
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThanOrEqualTo"
    threshold_type = "Forecasted"
    contact_emails = var.budget_alert_emails
  }
}

# --- ADLS Gen2 ----------------------------------------------------------------

resource "azurerm_storage_account" "lake" {
  name                            = "st${var.prefix}${var.environment}"
  resource_group_name             = data.azurerm_resource_group.this.name
  location                        = data.azurerm_resource_group.this.location
  account_kind                    = "StorageV2"
  account_tier                    = "Standard"
  account_replication_type        = "LRS"
  is_hns_enabled                  = true
  min_tls_version                 = "TLS1_2"
  shared_access_key_enabled       = false
  allow_nested_items_to_be_public = false
  tags                            = local.tags
}

# Raw Dynamics 365 exports (Azure Synapse Link for Dataverse).
resource "azurerm_storage_container" "landing" {
  name                  = "landing"
  storage_account_id    = azurerm_storage_account.lake.id
  container_access_type = "private"
}

# Unity Catalog managed storage for bronze, silver and gold tables.
resource "azurerm_storage_container" "lakehouse" {
  name                  = "lakehouse"
  storage_account_id    = azurerm_storage_account.lake.id
  container_access_type = "private"
}

# --- Identity for Unity Catalog -----------------------------------------------

resource "azurerm_databricks_access_connector" "this" {
  name                = "ac-${local.name}"
  resource_group_name = data.azurerm_resource_group.this.name
  location            = data.azurerm_resource_group.this.location
  tags                = local.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_role_assignment" "connector_blob_contributor" {
  scope                = azurerm_storage_account.lake.id
  role_definition_name = "Storage Blob Data Contributor"
  principal_id         = azurerm_databricks_access_connector.this.identity[0].principal_id
}

# --- Azure Databricks serverless workspace ------------------------------------
# azapi is used because `computeMode` is a create-only property not exposed by
# azurerm_databricks_workspace. Serverless workspaces have no managed VNet or
# NAT gateway, so there is no fixed monthly compute cost.

resource "azapi_resource" "workspace" {
  type      = "Microsoft.Databricks/workspaces@2026-01-01"
  name      = "dbw-${local.name}"
  parent_id = data.azurerm_resource_group.this.id
  location  = data.azurerm_resource_group.this.location
  tags      = local.tags

  body = {
    sku = {
      name = "premium"
    }
    properties = {
      computeMode         = "Serverless"
      publicNetworkAccess = "Enabled"
    }
  }

  schema_validation_enabled = false
  response_export_values    = ["properties.workspaceUrl", "properties.workspaceId"]
}
