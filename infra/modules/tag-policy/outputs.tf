output "assignment_ids" {
  description = "Policy assignment IDs by purpose."
  value = {
    require_tag_on_rg   = { for k, a in azurerm_subscription_policy_assignment.require_tag_on_rg : k => a.id }
    inherit_tag_from_rg = { for k, a in azurerm_subscription_policy_assignment.inherit_tag_from_rg : k => a.id }
    environment_values  = azurerm_subscription_policy_assignment.environment_values.id
    auto_shutdown       = azurerm_subscription_policy_assignment.auto_shutdown.id
  }
}

output "auto_shutdown_policy_rule" {
  description = "Policy rule of the auto-shutdown definition (decoded), for tests and review."
  value       = jsondecode(azurerm_policy_definition.auto_shutdown.policy_rule)
}
