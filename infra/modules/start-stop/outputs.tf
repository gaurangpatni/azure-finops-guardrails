output "automation_account_id" {
  description = "Automation account ID."
  value       = azurerm_automation_account.this.id
}

output "principal_id" {
  description = "Object ID of the Automation account's managed identity."
  value       = azurerm_automation_account.this.identity[0].principal_id
}

output "dry_run" {
  description = "Whether the deployed runbook only logs (true) or acts (false)."
  value       = var.dry_run
}

output "runbook_content" {
  description = "Runbook content as deployed (with the Terraform-set lines)."
  value       = local.runbook_content
}

output "role_actions" {
  description = "Actions granted to the runbook's identity."
  value       = one(azurerm_role_definition.operator.permissions).actions
}
