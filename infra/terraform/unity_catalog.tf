locals {
  catalog_name = "d365_${var.environment}"
  layers       = toset(["bronze", "silver", "gold"])
}

resource "databricks_storage_credential" "lake" {
  name    = "sc_${var.prefix}_${var.environment}"
  comment = "Managed identity access to the ADLS Gen2 lake account."

  azure_managed_identity {
    access_connector_id = azurerm_databricks_access_connector.this.id
  }

  depends_on = [azurerm_role_assignment.connector_blob_contributor]
}

resource "databricks_external_location" "landing" {
  name            = "el_${var.prefix}_${var.environment}_landing"
  url             = "abfss://${azurerm_storage_container.landing.name}@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lake.name
  read_only       = true
  comment         = "Raw Dynamics 365 exports (read-only)."
}

resource "databricks_external_location" "lakehouse" {
  name            = "el_${var.prefix}_${var.environment}_lakehouse"
  url             = "abfss://${azurerm_storage_container.lakehouse.name}@${azurerm_storage_account.lake.name}.dfs.core.windows.net/"
  credential_name = databricks_storage_credential.lake.name
  comment         = "Managed storage for the lakehouse catalog."
}

resource "databricks_catalog" "d365" {
  name         = local.catalog_name
  storage_root = databricks_external_location.lakehouse.url
  comment      = "Dynamics 365 lakehouse (${var.environment})."
}

resource "databricks_schema" "layer" {
  for_each     = local.layers
  catalog_name = databricks_catalog.d365.name
  name         = each.key
  comment      = "Medallion ${each.key} layer."
}
