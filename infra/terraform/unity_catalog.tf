locals {
  catalog_name = "d365_${var.environment}"

  # landing: raw files as delivered by the source (Azure Synapse Link layout)
  # bronze/silver/gold: medallion layers (Delta tables)
  # ops: operational files such as streaming checkpoints
  schemas = toset(["landing", "bronze", "silver", "gold", "ops"])

  # Objects are owned by the identity that ran the first apply. The CI identity gets
  # ALL PRIVILEGES (data access for the jobs it deploys) and MANAGE (grants and
  # ownership), so later changes can go through the pipeline.
  ci_principal       = databricks_service_principal.ci.application_id
  catalog_principals = toset(concat([local.ci_principal], var.data_admins))
}

# --- CI identity in the workspace ---------------------------------------------
# Azure roles do not make a service principal a workspace admin automatically,
# so it is added to the workspace `admins` group explicitly.

resource "databricks_service_principal" "ci" {
  application_id = var.ci_principal_application_id
  display_name   = "sp-${var.prefix}-github-${var.environment}"
}

data "databricks_group" "admins" {
  display_name = "admins"
}

resource "databricks_group_member" "ci_admin" {
  group_id  = data.databricks_group.admins.id
  member_id = databricks_service_principal.ci.id
}

# --- Storage access -------------------------------------------------------------

resource "databricks_storage_credential" "lake" {
  name    = "sc_${var.prefix}_${var.environment}"
  comment = "Managed identity access to the ADLS Gen2 lake account."

  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.this.id
  }

  depends_on = [azurerm_role_assignment.connector_blob_contributor]
}

# Writable: the sample-data task plays the role of Azure Synapse Link and lands
# files here. In a real deployment Synapse Link writes to this container.
resource "databricks_external_location" "landing" {
  name            = "el_${var.prefix}_${var.environment}_landing"
  url             = "abfss://${azurerm_storage_container.landing.name}@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lake.name
  comment         = "Raw Dynamics 365 exports (Azure Synapse Link layout)."
}

resource "databricks_external_location" "lakehouse" {
  name            = "el_${var.prefix}_${var.environment}_lakehouse"
  url             = "abfss://${azurerm_storage_container.lakehouse.name}@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lake.name
  comment         = "Managed storage for the lakehouse catalog."
}

# --- Catalog, schemas, volumes ----------------------------------------------------

resource "databricks_catalog" "d365" {
  name         = local.catalog_name
  storage_root = databricks_external_location.lakehouse.url
  comment      = "Dynamics 365 lakehouse (${var.environment})."
}

resource "databricks_schema" "this" {
  for_each     = local.schemas
  catalog_name = databricks_catalog.d365.name
  name         = each.key
  comment      = "${each.key} layer."
}

# External volume in a sub-directory, never at the root of an external location.
resource "databricks_volume" "synapse_link" {
  catalog_name     = databricks_catalog.d365.name
  schema_name      = databricks_schema.this["landing"].name
  name             = "synapse_link"
  volume_type      = "EXTERNAL"
  storage_location = "${databricks_external_location.landing.url}synapse_link"
  comment          = "Azure Synapse Link incremental folders (<batch timestamp>/<table>/*.csv)."
}

resource "databricks_volume" "checkpoints" {
  catalog_name = databricks_catalog.d365.name
  schema_name  = databricks_schema.this["ops"].name
  name         = "checkpoints"
  volume_type  = "MANAGED"
  comment      = "Structured Streaming checkpoints."
}

# --- Grants ------------------------------------------------------------------------
# ALL PRIVILEGES does not include MANAGE, so both are granted.

resource "databricks_grants" "storage_credential" {
  storage_credential = databricks_storage_credential.lake.id
  grant {
    principal  = local.ci_principal
    privileges = ["ALL_PRIVILEGES", "MANAGE"]
  }
}

resource "databricks_grants" "external_location" {
  for_each = {
    landing   = databricks_external_location.landing.id
    lakehouse = databricks_external_location.lakehouse.id
  }
  external_location = each.value
  grant {
    principal  = local.ci_principal
    privileges = ["ALL_PRIVILEGES", "MANAGE"]
  }
}

resource "databricks_grants" "catalog" {
  catalog = databricks_catalog.d365.name
  dynamic "grant" {
    for_each = local.catalog_principals
    content {
      principal  = grant.value
      privileges = ["ALL_PRIVILEGES", "MANAGE"]
    }
  }
}