# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_automation_account" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Automation/automationAccounts/aa-test"
    }
  }
  mock_resource "azurerm_role_definition" {
    defaults = {
      role_definition_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/providers/Microsoft.Authorization/roleDefinitions/33333333-3333-3333-3333-333333333333"
    }
  }
}

variables {
  name_prefix         = "sim-test-gwc"
  resource_group_name = "rg-sim-test-gwc"
  location            = "germanywestcentral"
  subscription_id     = "/subscriptions/00000000-0000-0000-0000-000000000000"
  target_scopes       = ["/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-test-gwc"]
  runbook_content     = "DRY_RUN = True  # set by Terraform\nDEFAULT_TIMEZONE = \"Europe/Berlin\"  # set by Terraform\nprint('runbook')\n"
  schedule_start_time = "2027-01-04T07:05:00Z"
}

run "dry_run_by_default" {
  command = plan

  assert {
    condition     = strcontains(azurerm_automation_runbook.start_stop.content, "DRY_RUN = True  # set by Terraform")
    error_message = "The deployed runbook must start in dry run."
  }

  assert {
    condition     = azurerm_automation_runbook.start_stop.runbook_type == "Python" && azurerm_automation_runtime_environment.python.runtime_version == "3.10"
    error_message = "Python runbook on the 3.10 runtime environment."
  }

  assert {
    condition     = azurerm_automation_schedule.hourly.frequency == "Hour" && azurerm_automation_schedule.hourly.interval == 1
    error_message = "Runs every hour."
  }
}

run "apply_mode_and_time_zone_are_set_from_terraform" {
  command = plan

  variables {
    dry_run          = false
    default_timezone = "America/New_York"
  }

  assert {
    condition     = strcontains(azurerm_automation_runbook.start_stop.content, "DRY_RUN = False  # set by Terraform") && strcontains(azurerm_automation_runbook.start_stop.content, "DEFAULT_TIMEZONE = \"America/New_York\"  # set by Terraform")
    error_message = "Terraform must rewrite the DRY_RUN and DEFAULT_TIMEZONE lines."
  }
}

run "least_privilege_role" {
  command = plan

  assert {
    condition     = alltrue([for a in output.role_actions : endswith(a, "/read") || endswith(a, "/start/action") || endswith(a, "/stop/action") || endswith(a, "/deallocate/action")])
    error_message = "The runbook role may only read, start, stop and deallocate."
  }

  assert {
    condition     = !contains(output.role_actions, "Microsoft.Compute/virtualMachines/delete") && !anytrue([for a in output.role_actions : strcontains(a, "*")])
    error_message = "No delete and no wildcards."
  }

  assert {
    condition     = length(azurerm_role_assignment.operator) == length(var.target_scopes) && alltrue([for k, r in azurerm_role_assignment.operator : r.scope == var.target_scopes[tonumber(k)]])
    error_message = "One role assignment per target resource group, nothing wider."
  }

  assert {
    condition     = azurerm_automation_account.this.local_authentication_enabled == false
    error_message = "No Automation account keys: the identity is the only credential."
  }
}

run "schedule_can_be_unlinked" {
  command = plan

  variables {
    schedule_enabled = false
  }

  assert {
    condition     = length(azurerm_automation_job_schedule.start_stop) == 0
    error_message = "schedule_enabled = false must leave the runbook unscheduled."
  }
}

run "rejects_subscription_scope" {
  command = plan

  variables {
    target_scopes = ["/subscriptions/00000000-0000-0000-0000-000000000000"]
  }

  expect_failures = [var.target_scopes]
}

run "rejects_runbook_without_terraform_lines" {
  command = plan

  variables {
    runbook_content = "print('no switches')\n"
  }

  expect_failures = [var.runbook_content]
}
