terraform {
  required_version = ">= 1.9, < 2.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    azapi = {
      source  = "Azure/azapi"
      version = "~> 2.0"
    }
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.0"
    }
  }
}

provider "azurerm" {
  features {}
  subscription_id     = var.subscription_id
  storage_use_azuread = true
}

provider "azapi" {
  subscription_id = var.subscription_id
}

# Workspace-level provider. Authenticates with the Azure CLI session (`az login`).
provider "databricks" {
  host                        = "https://${azapi_resource.workspace.output.properties.workspaceUrl}"
  azure_workspace_resource_id = azapi_resource.workspace.id
  auth_type                   = "azure-cli"
}
