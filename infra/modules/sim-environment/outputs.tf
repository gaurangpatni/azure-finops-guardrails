output "runner_ids" {
  description = "Resource IDs of the runner VMs."
  value       = azurerm_linux_virtual_machine.runner[*].id
}

output "runner_tags" {
  description = "Tags applied to the runner VMs (includes auto-shutdown)."
  value       = local.runner_tags
}

output "data_disk_ids" {
  description = "Resource IDs of the scenario data disks."
  value       = azurerm_managed_disk.scenario_data[*].id
}
