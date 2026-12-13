variable "name_prefix" {
  description = "Prefix for resource names, for example sim-dev-gwc."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{3,24}$", var.name_prefix))
    error_message = "name_prefix must be 3-24 lowercase letters, digits or hyphens."
  }
}

variable "resource_group_name" {
  description = "Resource group for the Automation account."
  type        = string
}

variable "location" {
  description = "Azure region of the Automation account."
  type        = string
}

variable "subscription_id" {
  description = "Subscription resource ID, /subscriptions/<guid>, where the custom role is defined."
  type        = string

  validation {
    condition     = can(regex("^/subscriptions/[0-9a-fA-F-]{36}$", var.subscription_id))
    error_message = "subscription_id must look like /subscriptions/00000000-0000-0000-0000-000000000000."
  }
}

variable "target_scopes" {
  description = "Resource group IDs the runbook may start and stop resources in. Never a subscription."
  type        = list(string)

  validation {
    condition     = length(var.target_scopes) > 0 && alltrue([for s in var.target_scopes : can(regex("^/subscriptions/[0-9a-fA-F-]{36}/resourceGroups/[^/]+$", s))])
    error_message = "target_scopes must be resource group IDs (/subscriptions/<id>/resourceGroups/<name>), at least one."
  }
}

variable "runbook_content" {
  description = "Content of automation/start_stop.py."
  type        = string

  validation {
    condition     = strcontains(var.runbook_content, "DRY_RUN = True  # set by Terraform") && strcontains(var.runbook_content, "DEFAULT_TIMEZONE = \"Europe/Berlin\"  # set by Terraform")
    error_message = "runbook_content must contain the DRY_RUN and DEFAULT_TIMEZONE lines that Terraform sets."
  }
}

variable "dry_run" {
  description = "true = the runbook only logs what it would start or stop. Switch to false after reading a few job logs."
  type        = bool
  default     = true
}

variable "default_timezone" {
  description = "IANA time zone for resources without an auto-shutdown-tz tag."
  type        = string
  default     = "Europe/Berlin"

  validation {
    condition     = can(regex("^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$", var.default_timezone))
    error_message = "default_timezone must be an IANA time zone name such as Europe/Berlin or UTC."
  }
}

variable "schedule_enabled" {
  description = "Link the runbook to the hourly schedule. false = run it only by hand."
  type        = bool
  default     = true
}

variable "schedule_start_time" {
  description = "First run (RFC 3339, at least 5 minutes in the future). null = next full hour plus 5 minutes."
  type        = string
  default     = null
}

variable "public_network_access_enabled" {
  description = "Public network access to the Automation account. Set to false only together with a private endpoint."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Tags for every resource."
  type        = map(string)
  default     = {}
}
