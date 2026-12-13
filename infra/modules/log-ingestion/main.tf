# Log ingestion tuning: what reaches Log Analytics, how long it is kept, and
# a hard daily limit.
#
#   workspace            daily cap (ingestion stops until the daily reset), 30-day retention
#   tables               per-table plan and retention; Basic plan for verbose tables
#   data collection rule Syslog from the runners: warning and above only, then a
#                        transformation drops known noisy rows before ingestion
#   DCR associations     one per runner VM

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
  # Rows dropped by the transformation: systemd and cron chatter and the
  # simulation health probe. Everything else at warning and above is kept.
  syslog_transform = join(" ", [
    "source",
    "| where ProcessName !in ('systemd-networkd', 'systemd-resolved', 'CRON')",
    "| where SyslogMessage !has 'GET /healthz'",
  ])
}

resource "azurerm_log_analytics_workspace" "this" {
  name                         = "log-${var.name_prefix}"
  location                     = var.location
  resource_group_name          = var.resource_group_name
  sku                          = "PerGB2018"
  retention_in_days            = var.retention_in_days
  daily_quota_gb               = var.daily_quota_gb
  internet_ingestion_enabled   = true
  internet_query_enabled       = true
  local_authentication_enabled = false
  tags                         = var.tags
}

resource "azurerm_log_analytics_workspace_table" "this" {
  for_each = var.tables

  name                    = each.key
  workspace_id            = azurerm_log_analytics_workspace.this.id
  plan                    = each.value.plan
  retention_in_days       = each.value.plan == "Basic" ? null : each.value.retention_in_days
  total_retention_in_days = each.value.total_retention_in_days
}

resource "azurerm_monitor_data_collection_rule" "syslog" {
  name                = "dcr-${var.name_prefix}-syslog"
  location            = var.location
  resource_group_name = var.resource_group_name
  kind                = "Linux"
  description         = "Syslog from simulation runners: warning and above, noisy processes dropped."
  tags                = var.tags

  destinations {
    log_analytics {
      name                  = "workspace"
      workspace_resource_id = azurerm_log_analytics_workspace.this.id
    }
  }

  data_sources {
    syslog {
      name           = "runner-syslog"
      facility_names = var.syslog_facilities
      log_levels     = var.syslog_levels
      streams        = ["Microsoft-Syslog"]
    }
  }

  data_flow {
    streams       = ["Microsoft-Syslog"]
    destinations  = ["workspace"]
    output_stream = "Microsoft-Syslog"
    transform_kql = local.syslog_transform
  }
}

resource "azurerm_monitor_data_collection_rule_association" "runner" {
  count = length(var.vm_ids)

  name                    = "dcra-syslog-${count.index + 1}"
  target_resource_id      = var.vm_ids[count.index]
  data_collection_rule_id = azurerm_monitor_data_collection_rule.syslog.id
  description             = "Runner Syslog through the filtered DCR."
}
