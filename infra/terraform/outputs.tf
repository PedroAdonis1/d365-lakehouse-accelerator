output "resource_group_name" {
  value = data.azurerm_resource_group.this.name
}

output "storage_account_name" {
  value = azurerm_storage_account.lake.name
}

output "databricks_workspace_url" {
  value = "https://${azapi_resource.workspace.output.properties.workspaceUrl}"
}

output "catalog_name" {
  value = databricks_catalog.d365.name
}

output "landing_volume_path" {
  value = "/Volumes/${databricks_catalog.d365.name}/landing/${databricks_volume.synapse_link.name}"
}
