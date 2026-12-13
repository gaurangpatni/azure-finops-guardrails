output "resource_group_name" {
  description = "Resource group of the environment."
  value       = azurerm_resource_group.sim.name
}

output "runner_ids" {
  description = "Runner VM IDs."
  value       = module.sim_environment.runner_ids
}

output "automation_account_id" {
  description = "Automation account that runs the start/stop runbook."
  value       = module.start_stop.automation_account_id
}

output "start_stop_dry_run" {
  description = "Whether the start/stop runbook only logs (true) or acts (false)."
  value       = module.start_stop.dry_run
}

output "log_analytics_workspace_id" {
  description = "Log Analytics workspace ID."
  value       = module.log_ingestion.workspace_id
}

output "cost_action_group_id" {
  description = "Action group for budget notifications."
  value       = module.cost_guardrails.action_group_id
}
