variable "subscription_id" {
  description = "Azure subscription ID."
  type        = string
}

variable "location" {
  description = "Azure region. Must support Azure Databricks serverless workspaces."
  type        = string
  default     = "westeurope"
}

variable "prefix" {
  description = "Short lowercase prefix for resource names."
  type        = string
  default     = "d365lh"

  validation {
    condition     = can(regex("^[a-z0-9]{3,10}$", var.prefix))
    error_message = "prefix must be 3-10 lowercase letters or digits."
  }
}

variable "environment" {
  description = "Environment name, used in resource and catalog names."
  type        = string
  default     = "dev"
}

variable "monthly_budget_eur" {
  description = "Monthly cost budget for the resource group, in the billing currency."
  type        = number
  default     = 30
}

variable "budget_alert_emails" {
  description = "Emails notified when the budget thresholds are reached."
  type        = list(string)
}

variable "budget_start_date" {
  description = "Budget start date (first day of a month, RFC3339), e.g. 2027-01-01T00:00:00Z."
  type        = string
}

variable "tags" {
  description = "Extra tags applied to all Azure resources."
  type        = map(string)
  default     = {}
}
