variable "name_prefix" {
  description = "Prefix for policy and assignment names."
  type        = string

  validation {
    # Subscription policy assignment names allow at most 64 characters; the
    # longest suffix here is 30.
    condition     = can(regex("^[a-z0-9-]{3,24}$", var.name_prefix))
    error_message = "name_prefix must be 3-24 lowercase letters, digits or hyphens."
  }
}

variable "subscription_id" {
  description = "Subscription resource ID, /subscriptions/<guid>."
  type        = string

  validation {
    condition     = can(regex("^/subscriptions/[0-9a-fA-F-]{36}$", var.subscription_id))
    error_message = "subscription_id must look like /subscriptions/00000000-0000-0000-0000-000000000000."
  }
}

variable "location" {
  description = "Location of the managed identities used by the modify assignments."
  type        = string
}

variable "required_tags" {
  description = "Tags every resource group must have; resources inherit them when missing."
  type        = list(string)
  default     = ["cost-center", "owner", "environment"]

  validation {
    condition     = length(var.required_tags) > 0 && alltrue([for t in var.required_tags : can(regex("^[a-z][a-z0-9-]{1,30}$", t))])
    error_message = "required_tags must be lowercase names (letters, digits, hyphens), at least one."
  }
}

variable "environment_values" {
  description = "Allowed values of the environment tag."
  type        = list(string)
  default     = ["dev", "test", "prod"]
}

variable "non_production_values" {
  description = "environment tag values whose compute needs an auto-shutdown tag."
  type        = list(string)
  default     = ["dev", "test"]

  validation {
    condition     = !contains(var.non_production_values, "prod")
    error_message = "prod must not be in non_production_values."
  }
}

variable "auto_shutdown_effect" {
  description = "Effect of the auto-shutdown rule: Audit (report only), Deny or Disabled."
  type        = string
  default     = "Audit"

  validation {
    condition     = contains(["Audit", "Deny", "Disabled"], var.auto_shutdown_effect)
    error_message = "auto_shutdown_effect must be Audit, Deny or Disabled."
  }
}

variable "enforce" {
  description = "false = every assignment reports only (DoNotEnforce), for rolling out to a subscription that already has resources."
  type        = bool
  default     = true
}
