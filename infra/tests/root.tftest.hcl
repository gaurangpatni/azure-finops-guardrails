# Root module wiring, with a mocked azurerm provider: no Azure login needed.
# IDs are mocked in their real format because the provider parses them at plan.

mock_provider "azurerm" {
  mock_data "azurerm_subscription" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000"
    }
  }
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Network/networkSecurityGroups/nsg-test"
    }
  }
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-runners"
    }
  }
  mock_resource "azurerm_network_interface" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Network/networkInterfaces/nic-test"
    }
  }
  mock_resource "azurerm_linux_virtual_machine" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Compute/virtualMachines/vm-test"
    }
  }
  mock_resource "azurerm_managed_disk" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Compute/disks/disk-test"
    }
  }
  mock_resource "azurerm_log_analytics_workspace" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.OperationalInsights/workspaces/log-test"
    }
  }
  mock_resource "azurerm_monitor_data_collection_rule" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Insights/dataCollectionRules/dcr-test"
    }
  }
  mock_resource "azurerm_monitor_action_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Insights/actionGroups/ag-test"
    }
  }
  mock_resource "azurerm_automation_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Automation/automationAccounts/aa-test"
    }
  }
  mock_resource "azurerm_role_definition" {
    defaults = {
      role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/33333333-3333-3333-3333-333333333333"
    }
  }
  mock_resource "azurerm_policy_definition" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/policyDefinitions/test"
    }
  }
}

# Public half of a throwaway key generated for these tests; the private half was never saved.
variables {
  admin_ssh_public_key  = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIB05D5u57khzSS8ji5Od3o8Yw4dSt4kXvbs8usE88ZoC throwaway-test-key"
  budget_contact_emails = ["sim-platform@example.com"]
}

run "resource_group_has_cost_tags" {
  command = plan

  assert {
    condition     = azurerm_resource_group.sim.name == "rg-sim-dev-gwc"
    error_message = "Resource group name follows rg-<workload>-<environment>-<region>."
  }

  assert {
    condition     = alltrue([for t in ["cost-center", "owner", "environment"] : contains(keys(azurerm_resource_group.sim.tags), t)])
    error_message = "The resource group carries every required cost tag (resources inherit them through policy)."
  }
}

run "budget_matches_the_cost_gate" {
  command = plan

  assert {
    condition     = var.monthly_budget == 500
    error_message = "monthly_budget must equal monthly_budget in config/cost-policy.yaml (500)."
  }
}

run "start_stop_starts_in_dry_run" {
  command = plan

  assert {
    condition     = module.start_stop.dry_run == true
    error_message = "The start/stop runbook must start in dry run."
  }

  assert {
    condition     = strcontains(module.start_stop.runbook_content, "DRY_RUN = True  # set by Terraform")
    error_message = "The real runbook file must contain the dry-run line."
  }
}
