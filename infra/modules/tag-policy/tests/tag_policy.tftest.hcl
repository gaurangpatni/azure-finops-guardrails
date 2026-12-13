# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_policy_definition" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/policyDefinitions/test"
    }
  }
  mock_resource "azurerm_subscription_policy_assignment" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/policyAssignments/test"
    }
  }
}

variables {
  name_prefix     = "sim-test-gwc"
  subscription_id = "/subscriptions/00000000-0000-0000-0000-000000000000"
  location        = "germanywestcentral"
}

run "one_require_and_one_inherit_assignment_per_tag" {
  command = plan

  assert {
    condition     = toset(keys(azurerm_subscription_policy_assignment.require_tag_on_rg)) == toset(["cost-center", "owner", "environment"])
    error_message = "Require-tag assignments for cost-center, owner and environment."
  }

  assert {
    condition     = alltrue([for a in azurerm_subscription_policy_assignment.require_tag_on_rg : endswith(a.policy_definition_id, "96670d01-0a4d-4649-9c89-2d3abc0a5025")])
    error_message = "Must use the built-in 'Require a tag on resource groups'."
  }

  assert {
    condition     = alltrue([for a in azurerm_subscription_policy_assignment.inherit_tag_from_rg : endswith(a.policy_definition_id, "ea3f2387-9b95-492a-a190-fcdc54f7b070") && a.identity[0].type == "SystemAssigned"])
    error_message = "Inherit assignments use the built-in modify policy with a managed identity."
  }

  assert {
    condition     = alltrue([for r in azurerm_role_assignment.inherit_tag_from_rg : r.role_definition_name == "Tag Contributor"])
    error_message = "Modify identities only get Tag Contributor."
  }
}

run "auto_shutdown_rule" {
  command = plan

  assert {
    condition     = azurerm_policy_definition.auto_shutdown.mode == "Indexed" && strcontains(azurerm_policy_definition.auto_shutdown.policy_rule, "weekdays-##-##")
    error_message = "The auto-shutdown definition must check the tag format."
  }

  assert {
    condition     = jsondecode(azurerm_subscription_policy_assignment.auto_shutdown.parameters).effect.value == "Audit"
    error_message = "The auto-shutdown rule starts in Audit."
  }

  assert {
    condition     = contains(output.auto_shutdown_policy_rule["if"]["allOf"][0]["in"], "Microsoft.Compute/virtualMachines")
    error_message = "VMs are in scope of the auto-shutdown rule."
  }
}

run "report_only_rollout" {
  command = plan

  variables {
    enforce = false
  }

  assert {
    condition     = alltrue([for a in azurerm_subscription_policy_assignment.require_tag_on_rg : a.enforce == false]) && azurerm_subscription_policy_assignment.auto_shutdown.enforce == false
    error_message = "enforce = false must switch every assignment to DoNotEnforce."
  }
}

run "rejects_prod_as_non_production" {
  command = plan

  variables {
    non_production_values = ["dev", "prod"]
  }

  expect_failures = [var.non_production_values]
}

run "rejects_unknown_effect" {
  command = plan

  variables {
    auto_shutdown_effect = "Modify"
  }

  expect_failures = [var.auto_shutdown_effect]
}
