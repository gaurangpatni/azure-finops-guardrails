# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-runners"
    }
  }
  mock_resource "azurerm_network_interface" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkInterfaces/nic-test"
    }
  }
  mock_resource "azurerm_linux_virtual_machine" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Compute/virtualMachines/vm-test"
    }
  }
  mock_resource "azurerm_managed_disk" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Compute/disks/disk-test"
    }
  }
  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-test"
    }
  }
}

variables {
  name_prefix          = "sim-test-gwc"
  resource_group_name  = "rg-sim-test-gwc"
  location             = "germanywestcentral"
  admin_ssh_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIB05D5u57khzSS8ji5Od3o8Yw4dSt4kXvbs8usE88ZoC throwaway-test-key"
  tags = {
    "cost-center" = "cc-4410-simulation"
    owner         = "sim-platform"
    environment   = "test"
  }
}

run "runners_carry_cost_and_schedule_tags" {
  command = plan

  assert {
    condition     = length(azurerm_linux_virtual_machine.runner) == 2
    error_message = "Two runners by default."
  }

  assert {
    condition     = alltrue([for vm in azurerm_linux_virtual_machine.runner : vm.tags["auto-shutdown"] == "weekdays-19-08" && vm.tags["cost-center"] == "cc-4410-simulation"])
    error_message = "Every runner needs the auto-shutdown tag and the cost tags."
  }
}

run "no_public_exposure_and_ssh_keys_only" {
  command = plan

  assert {
    condition     = alltrue([for vm in azurerm_linux_virtual_machine.runner : vm.disable_password_authentication])
    error_message = "Password login must be disabled."
  }

  assert {
    condition     = alltrue([for nic in azurerm_network_interface.runner : nic.ip_configuration[0].public_ip_address_id == null])
    error_message = "Runners must not have public IPs."
  }

  assert {
    condition     = alltrue([for d in azurerm_managed_disk.scenario_data : d.public_network_access_enabled == false && d.network_access_policy == "DenyAll"])
    error_message = "Data disks must not be exportable over the internet."
  }
}

run "disk_types_match_the_cost_estimate" {
  command = plan

  # scripts/cost_estimate.py prices OS disks as Standard SSD and data disks as
  # Premium SSD by size; these asserts keep the two in step.
  assert {
    condition     = alltrue([for vm in azurerm_linux_virtual_machine.runner : vm.os_disk[0].storage_account_type == "StandardSSD_LRS" && vm.os_disk[0].disk_size_gb == 64])
    error_message = "OS disks must be 64 GiB Standard SSD (E6)."
  }

  assert {
    condition     = alltrue([for d in azurerm_managed_disk.scenario_data : d.storage_account_type == "Premium_LRS" && d.disk_size_gb == 128])
    error_message = "Data disks must be 128 GiB Premium SSD (P10)."
  }
}

run "zero_runners_is_allowed" {
  command = plan

  variables {
    runner_count = 0
  }

  assert {
    condition     = length(azurerm_linux_virtual_machine.runner) == 0 && length(azurerm_managed_disk.scenario_data) == 0
    error_message = "runner_count = 0 must remove all runners and their disks."
  }
}

run "rejects_bad_schedule_tag" {
  command = plan

  variables {
    auto_shutdown = "weekends-19-08"
  }

  expect_failures = [var.auto_shutdown]
}

run "rejects_missing_cost_tags" {
  command = plan

  variables {
    tags = { owner = "sim-platform" }
  }

  expect_failures = [var.tags]
}

run "rejects_password_style_key" {
  command = plan

  variables {
    admin_ssh_public_key = "hunter2"
  }

  expect_failures = [var.admin_ssh_public_key]
}
