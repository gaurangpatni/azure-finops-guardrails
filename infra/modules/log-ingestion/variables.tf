variable "name_prefix" {
  description = "Prefix for resource names, for example sim-dev-gwc."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group for the workspace and the data collection rule."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "daily_quota_gb" {
  description = "Daily ingestion cap in GB. When reached, ingestion stops until the daily reset time. -1 (no cap) is not allowed here."
  type        = number
  default     = 1

  validation {
    condition     = var.daily_quota_gb > 0
    error_message = "daily_quota_gb must be greater than 0: every workspace in this repository has a cap."
  }
}

variable "retention_in_days" {
  description = "Workspace default retention (interactive) in days. 30 is included in the ingestion price."
  type        = number
  default     = 30

  validation {
    condition     = var.retention_in_days >= 30 && var.retention_in_days <= 730
    error_message = "retention_in_days must be between 30 and 730."
  }
}

variable "tables" {
  description = "Per-table plan and retention. Basic-plan tables have fixed interactive retention, so retention_in_days is ignored for them."
  type = map(object({
    plan                    = string
    retention_in_days       = optional(number)
    total_retention_in_days = optional(number)
  }))
  default = {
    Syslog         = { plan = "Analytics", retention_in_days = 30, total_retention_in_days = 90 }
    Perf           = { plan = "Analytics", retention_in_days = 30, total_retention_in_days = 30 }
    AppTraces      = { plan = "Basic", total_retention_in_days = 30 }
    ContainerLogV2 = { plan = "Basic", total_retention_in_days = 30 }
  }

  validation {
    condition     = alltrue([for t in values(var.tables) : contains(["Analytics", "Basic"], t.plan)])
    error_message = "plan must be Analytics or Basic (azurerm_log_analytics_workspace_table supports no other plan)."
  }

  # Tables Microsoft lists as supporting the Basic plan that this environment
  # may write (learn.microsoft.com, "Tables that support the Basic table
  # plan", checked 2026-12-05). AzureDiagnostics, for example, is not one.
  validation {
    condition     = alltrue([for name, t in var.tables : t.plan != "Basic" || contains(["AppTraces", "ContainerLogV2"], name)])
    error_message = "Only AppTraces and ContainerLogV2 may use the Basic plan here (tables Microsoft lists as Basic-capable)."
  }

  validation {
    condition     = alltrue([for t in values(var.tables) : t.retention_in_days == null || (t.retention_in_days >= 4 && t.retention_in_days <= 730)])
    error_message = "retention_in_days must be between 4 and 730."
  }
}

variable "syslog_facilities" {
  description = "Syslog facilities collected from the runners."
  type        = list(string)
  default     = ["auth", "authpriv", "daemon", "kern", "syslog", "user"]
}

variable "syslog_levels" {
  description = "Syslog levels collected. Debug, Info and Notice are left on the VM."
  type        = list(string)
  default     = ["Warning", "Error", "Critical", "Alert", "Emergency"]

  validation {
    condition     = length(setintersection(var.syslog_levels, ["Debug", "Info", "*"])) == 0
    error_message = "syslog_levels must not include Debug, Info or *: they are the bulk of the volume."
  }
}

variable "vm_ids" {
  description = "VM IDs to associate with the Syslog data collection rule."
  type        = list(string)
  default     = []
}

variable "tags" {
  description = "Tags for every resource."
  type        = map(string)
  default     = {}
}
