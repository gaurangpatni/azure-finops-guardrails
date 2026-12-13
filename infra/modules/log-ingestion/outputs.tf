output "workspace_id" {
  description = "Log Analytics workspace ID."
  value       = azurerm_log_analytics_workspace.this.id
}

output "daily_quota_gb" {
  description = "Daily ingestion cap in GB."
  value       = azurerm_log_analytics_workspace.this.daily_quota_gb
}

output "basic_tables" {
  description = "Tables on the Basic plan."
  value       = sort([for name, t in var.tables : name if t.plan == "Basic"])
}

output "data_collection_rule_id" {
  description = "Syslog data collection rule ID."
  value       = azurerm_monitor_data_collection_rule.syslog.id
}

output "syslog_transform" {
  description = "KQL transformation applied before ingestion."
  value       = local.syslog_transform
}
