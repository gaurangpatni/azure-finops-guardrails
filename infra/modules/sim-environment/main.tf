# Simulation dev/test environment: the workload whose cost is estimated on
# every pull request.
#
#   virtual network + subnet (NSG, no inbound from the internet)
#   └── N simulation runners (Linux VMs, no public IP)
#       ├── OS disk (Standard SSD)
#       ├── data disk for scenario files (Premium SSD)
#       └── Azure Monitor Agent (sends Syslog through the DCR in log-ingestion)
#
# Runners carry the auto-shutdown tag. The start/stop runbook
# (automation/start_stop.py) deallocates them outside working hours; disks
# keep billing while a VM is deallocated, which the cost estimate shows.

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
  runner_tags = merge(var.tags, {
    role            = "sim-runner"
    "auto-shutdown" = var.auto_shutdown
  })
}

resource "azurerm_network_security_group" "runners" {
  name                = "nsg-${var.name_prefix}-runners"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags

  # No inbound rules: runners pull work from a queue and are reached through
  # Azure Bastion or Run Command, never from the internet.
}

resource "azurerm_virtual_network" "this" {
  name                = "vnet-${var.name_prefix}"
  location            = var.location
  resource_group_name = var.resource_group_name
  address_space       = [var.address_space]
  tags                = var.tags
}

resource "azurerm_subnet" "runners" {
  name                            = "snet-runners"
  resource_group_name             = var.resource_group_name
  virtual_network_name            = azurerm_virtual_network.this.name
  address_prefixes                = [cidrsubnet(var.address_space, 2, 0)]
  default_outbound_access_enabled = false
}

resource "azurerm_subnet_network_security_group_association" "runners" {
  subnet_id                 = azurerm_subnet.runners.id
  network_security_group_id = azurerm_network_security_group.runners.id
}

resource "azurerm_network_interface" "runner" {
  count = var.runner_count

  name                = "nic-${var.name_prefix}-runner-${count.index + 1}"
  location            = var.location
  resource_group_name = var.resource_group_name
  tags                = var.tags

  ip_configuration {
    name                          = "internal"
    subnet_id                     = azurerm_subnet.runners.id
    private_ip_address_allocation = "Dynamic"
  }
}

resource "azurerm_linux_virtual_machine" "runner" {
  #checkov:skip=CKV_AZURE_50:The Azure Monitor Agent extension is required to send Syslog through the data collection rule.
  #checkov:skip=CKV2_AZURE_12:Dev/test simulation runners are rebuilt from code; scenario data lives in source control and blob storage, not on the VM.
  count = var.runner_count

  name                            = "vm-${var.name_prefix}-runner-${count.index + 1}"
  location                        = var.location
  resource_group_name             = var.resource_group_name
  size                            = var.runner_size
  admin_username                  = var.admin_username
  disable_password_authentication = true
  encryption_at_host_enabled      = var.encryption_at_host_enabled
  allow_extension_operations      = true
  provision_vm_agent              = true
  network_interface_ids           = [azurerm_network_interface.runner[count.index].id]
  tags                            = local.runner_tags

  admin_ssh_key {
    username   = var.admin_username
    public_key = var.admin_ssh_public_key
  }

  os_disk {
    name                 = "osdisk-${var.name_prefix}-runner-${count.index + 1}"
    caching              = "ReadWrite"
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = var.os_disk_size_gb
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }

  identity {
    type = "SystemAssigned"
  }

  boot_diagnostics {
    # Managed storage account: no extra resource, no public endpoint to manage.
    storage_account_uri = null
  }
}

resource "azurerm_managed_disk" "scenario_data" {
  #checkov:skip=CKV_AZURE_93:Platform-managed keys are enough for synthetic dev/test scenario data; customer-managed keys are a production control.
  count = var.runner_count

  name                          = "disk-${var.name_prefix}-runner-${count.index + 1}-data"
  location                      = var.location
  resource_group_name           = var.resource_group_name
  storage_account_type          = "Premium_LRS"
  create_option                 = "Empty"
  disk_size_gb                  = var.data_disk_size_gb
  public_network_access_enabled = false
  network_access_policy         = "DenyAll"
  tags                          = merge(var.tags, { role = "sim-runner-data" })
}

resource "azurerm_virtual_machine_data_disk_attachment" "scenario_data" {
  count = var.runner_count

  managed_disk_id    = azurerm_managed_disk.scenario_data[count.index].id
  virtual_machine_id = azurerm_linux_virtual_machine.runner[count.index].id
  lun                = 0
  caching            = "ReadOnly"
}

resource "azurerm_virtual_machine_extension" "monitor_agent" {
  count = var.runner_count

  name                       = "AzureMonitorLinuxAgent"
  virtual_machine_id         = azurerm_linux_virtual_machine.runner[count.index].id
  publisher                  = "Microsoft.Azure.Monitor"
  type                       = "AzureMonitorLinuxAgent"
  type_handler_version       = "1.0"
  auto_upgrade_minor_version = true
  automatic_upgrade_enabled  = true
  tags                       = var.tags
}
