# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.OperationalInsights/workspaces/log-test"
    }
  }
  mock_resource "azurerm_monitor_data_collection_rule" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/dataCollectionRules/dcr-test"
    }
  }
}

variables {
  name_prefix         = "sim-test-gwc"
  resource_group_name = "rg-sim-test-gwc"
  location            = "germanywestcentral"
  vm_ids = [
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-test-gwc/providers/Microsoft.Compute/virtualMachines/vm-1",
    "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-test-gwc/providers/Microsoft.Compute/virtualMachines/vm-2",
  ]
}

run "daily_cap_and_retention" {
  command = plan

  assert {
    condition     = azurerm_log_analytics_workspace.this.daily_quota_gb == 1 && azurerm_log_analytics_workspace.this.retention_in_days == 30
    error_message = "1 GB/day cap and 30-day retention by default."
  }
}

run "basic_plan_for_verbose_tables" {
  command = plan

  assert {
    condition     = join(",", output.basic_tables) == "AppTraces,ContainerLogV2"
    error_message = "AppTraces and ContainerLogV2 use the Basic plan."
  }

  assert {
    condition     = azurerm_log_analytics_workspace_table.this["AppTraces"].retention_in_days == null
    error_message = "Basic tables must not set retention_in_days (fixed by the plan)."
  }

  assert {
    condition     = azurerm_log_analytics_workspace_table.this["Syslog"].plan == "Analytics" && azurerm_log_analytics_workspace_table.this["Syslog"].total_retention_in_days == 90
    error_message = "Syslog stays Analytics, 30 days interactive, 90 days total."
  }
}

run "syslog_is_filtered_before_ingestion" {
  command = plan

  assert {
    condition     = !contains(azurerm_monitor_data_collection_rule.syslog.data_sources[0].syslog[0].log_levels, "Info") && !contains(azurerm_monitor_data_collection_rule.syslog.data_sources[0].syslog[0].log_levels, "Debug")
    error_message = "Info and Debug stay on the VM."
  }

  assert {
    condition     = startswith(azurerm_monitor_data_collection_rule.syslog.data_flow[0].transform_kql, "source | where ProcessName !in")
    error_message = "The transformation must drop noisy processes."
  }

  assert {
    condition     = length(azurerm_monitor_data_collection_rule_association.runner) == 2
    error_message = "One DCR association per runner."
  }
}

run "rejects_no_cap" {
  command = plan

  variables {
    daily_quota_gb = -1
  }

  expect_failures = [var.daily_quota_gb]
}

run "rejects_basic_plan_on_unsupported_table" {
  command = plan

  variables {
    tables = {
      AzureDiagnostics = { plan = "Basic" }
    }
  }

  expect_failures = [var.tables]
}

run "rejects_info_level" {
  command = plan

  variables {
    syslog_levels = ["Info", "Warning"]
  }

  expect_failures = [var.syslog_levels]
}
