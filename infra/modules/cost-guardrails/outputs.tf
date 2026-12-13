output "action_group_id" {
  description = "Action group that receives every budget notification."
  value       = azurerm_monitor_action_group.cost.id
}

output "notification_count" {
  description = "Notifications per budget (actual plus forecast thresholds)."
  value       = length(local.notifications)
}

output "budget_ids" {
  description = "Resource group budget IDs, keyed like var.resource_group_budgets."
  value       = { for k, b in azurerm_consumption_budget_resource_group.this : k => b.id }
}
