# Tag-based start/stop for dev/test compute, as an Azure Automation runbook.
#
#   Automation account (system-assigned identity, Python 3.10 runtime)
#   └── runbook start_stop.py, run every hour at :05 by a schedule
#   custom role "start/stop operator": read + start + deallocate/stop only,
#   assigned on the target resource groups, nowhere else
#
# The runbook finds resources with an auto-shutdown tag through Azure Resource
# Graph and switches them off (or on) per the tag. Dry run is the default:
# it logs what it would do and changes nothing until var.dry_run = false.

terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

locals {
  # Two lines in automation/start_stop.py are set from Terraform, so the
  # runbook needs no parameters (Python runbooks only receive positional
  # arguments) and the dry-run switch is visible in code review.
  dry_run_line = "DRY_RUN = True  # set by Terraform"
  tz_line      = "DEFAULT_TIMEZONE = \"Europe/Berlin\"  # set by Terraform"

  runbook_content = replace(
    replace(var.runbook_content, local.dry_run_line, "DRY_RUN = ${var.dry_run ? "True" : "False"}  # set by Terraform"),
    local.tz_line,
    "DEFAULT_TIMEZONE = \"${var.default_timezone}\"  # set by Terraform",
  )

  # Next full hour plus 5 minutes: always at least 5 minutes in the future,
  # as Azure Automation requires.
  start_time = coalesce(var.schedule_start_time, formatdate("YYYY-MM-DD'T'hh:05:00Z", timeadd(plantimestamp(), "1h")))
}

resource "azurerm_automation_account" "this" {
  #checkov:skip=CKV2_AZURE_24:Automation variables are not used; the runbook has no secrets (managed identity only).
  name                          = "aa-${var.name_prefix}-startstop"
  location                      = var.location
  resource_group_name           = var.resource_group_name
  sku_name                      = "Basic"
  local_authentication_enabled  = false
  public_network_access_enabled = var.public_network_access_enabled
  tags                          = var.tags

  identity {
    type = "SystemAssigned"
  }
}

resource "azurerm_automation_runtime_environment" "python" {
  name                  = "python-3-10"
  automation_account_id = azurerm_automation_account.this.id
  location              = var.location
  runtime_language      = "Python"
  runtime_version       = "3.10"
  description           = "Python 3.10 for the start/stop runbook (standard library only, no packages)."
  tags                  = var.tags
}

resource "azurerm_automation_runbook" "start_stop" {
  name                     = "start-stop-by-tag"
  location                 = var.location
  resource_group_name      = var.resource_group_name
  automation_account_name  = azurerm_automation_account.this.name
  runbook_type             = "Python"
  runtime_environment_name = azurerm_automation_runtime_environment.python.name
  log_verbose              = false
  log_progress             = false
  description              = "Stops and starts resources by their auto-shutdown tag. Dry run: ${var.dry_run}."
  content                  = local.runbook_content
  tags                     = var.tags
}

resource "azurerm_automation_schedule" "hourly" {
  name                    = "hourly-at-05"
  resource_group_name     = var.resource_group_name
  automation_account_name = azurerm_automation_account.this.name
  frequency               = "Hour"
  interval                = 1
  start_time              = local.start_time
  timezone                = "Etc/UTC"
  description             = "Every hour at :05. The runbook converts to each resource's time zone."

  lifecycle {
    # Fixed at first apply; later plans must not move it.
    ignore_changes = [start_time]
  }
}

resource "azurerm_automation_job_schedule" "start_stop" {
  count = var.schedule_enabled ? 1 : 0

  resource_group_name     = var.resource_group_name
  automation_account_name = azurerm_automation_account.this.name
  runbook_name            = azurerm_automation_runbook.start_stop.name
  schedule_name           = azurerm_automation_schedule.hourly.name
}

resource "azurerm_role_definition" "operator" {
  name              = "${var.name_prefix} start-stop operator"
  scope             = var.subscription_id
  description       = "Read, start and stop (deallocate) VMs, AKS clusters and PostgreSQL flexible servers. Used by the start/stop runbook."
  assignable_scopes = var.target_scopes

  permissions {
    actions = [
      "Microsoft.Compute/virtualMachines/read",
      "Microsoft.Compute/virtualMachines/start/action",
      "Microsoft.Compute/virtualMachines/deallocate/action",
      "Microsoft.ContainerService/managedClusters/read",
      "Microsoft.ContainerService/managedClusters/start/action",
      "Microsoft.ContainerService/managedClusters/stop/action",
      "Microsoft.DBforPostgreSQL/flexibleServers/read",
      "Microsoft.DBforPostgreSQL/flexibleServers/start/action",
      "Microsoft.DBforPostgreSQL/flexibleServers/stop/action",
    ]
    not_actions = []
  }
}

resource "azurerm_role_assignment" "operator" {
  # Keyed by position, not by the scope ID: the IDs are only known after apply,
  # and for_each keys must be known at plan time.
  for_each = { for i, s in var.target_scopes : tostring(i) => s }

  scope              = each.value
  role_definition_id = azurerm_role_definition.operator.role_definition_resource_id
  principal_id       = azurerm_automation_account.this.identity[0].principal_id
  principal_type     = "ServicePrincipal"
}
