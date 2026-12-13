variable "workload" {
  description = "Workload name used in resource names and the workload tag."
  type        = string
  default     = "sim"
}

variable "environment" {
  description = "Environment name: dev or test (prod is not built from this sample)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "test"], var.environment)
    error_message = "environment must be dev or test."
  }
}

variable "location" {
  description = "Azure region. The price snapshot covers germanywestcentral."
  type        = string
  default     = "germanywestcentral"
}

variable "location_short" {
  description = "Short region code used in names."
  type        = string
  default     = "gwc"
}

variable "cost_center" {
  description = "Value of the cost-center tag."
  type        = string
  default     = "cc-4410-simulation"
}

variable "owner" {
  description = "Value of the owner tag: the team that answers for this spend."
  type        = string
  default     = "sim-platform"
}

variable "extra_tags" {
  description = "Additional tags for every resource."
  type        = map(string)
  default     = {}
}

variable "runner_count" {
  description = "Number of simulation runner VMs."
  type        = number
  default     = 2
}

variable "runner_size" {
  description = "VM size of each runner."
  type        = string
  default     = "Standard_D4s_v5"
}

variable "auto_shutdown" {
  description = "auto-shutdown tag on the runners: weekdays-HH-HH, daily-HH-HH (stop hour, start hour) or never."
  type        = string
  default     = "weekdays-19-08"
}

variable "timezone" {
  description = "Time zone for auto-shutdown schedules without their own auto-shutdown-tz tag."
  type        = string
  default     = "Europe/Berlin"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for the runners' admin user."
  type        = string
}

variable "log_daily_quota_gb" {
  description = "Log Analytics daily ingestion cap in GB."
  type        = number
  default     = 1
}

variable "monthly_budget" {
  description = "Monthly budget for the environment's resource group, in the billing currency. Must equal monthly_budget in config/cost-policy.yaml (checked by tests/test_cost_gate.py)."
  type        = number
  default     = 500
}

variable "subscription_budget_amount" {
  description = "Monthly budget for the whole subscription. null = none."
  type        = number
  default     = null
}

variable "budget_contact_emails" {
  description = "Who receives budget and anomaly emails."
  type        = list(string)
}

variable "anomaly_alert_enabled" {
  description = "Create the subscription cost anomaly alert (one per subscription is enough)."
  type        = bool
  default     = true
}

variable "start_stop_dry_run" {
  description = "true = the start/stop runbook only logs what it would do."
  type        = bool
  default     = true
}

variable "auto_shutdown_policy_effect" {
  description = "Effect of the auto-shutdown tag policy: Audit, Deny or Disabled."
  type        = string
  default     = "Audit"
}

variable "policy_enforce" {
  description = "false = every policy assignment reports only (DoNotEnforce)."
  type        = bool
  default     = true
}
