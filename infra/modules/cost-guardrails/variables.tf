variable "name_prefix" {
  description = "Prefix for resource names, for example sim-dev-gwc."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{3,24}$", var.name_prefix))
    error_message = "name_prefix must be 3-24 lowercase letters, digits or hyphens (anomaly alert names allow no other characters)."
  }
}

variable "resource_group_name" {
  description = "Resource group for the action group."
  type        = string
}

variable "subscription_id" {
  description = "Subscription resource ID, /subscriptions/<guid>."
  type        = string

  validation {
    condition     = can(regex("^/subscriptions/[0-9a-fA-F-]{36}$", var.subscription_id))
    error_message = "subscription_id must look like /subscriptions/00000000-0000-0000-0000-000000000000."
  }
}

variable "contact_emails" {
  description = "Who receives budget and anomaly emails."
  type        = list(string)

  validation {
    condition     = length(var.contact_emails) > 0 && alltrue([for e in var.contact_emails : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", e))])
    error_message = "contact_emails must hold at least one valid email address."
  }
}

variable "action_group_short_name" {
  description = "Short name of the action group (shown in SMS and email, max 12 characters)."
  type        = string
  default     = "cost-alerts"

  validation {
    condition     = length(var.action_group_short_name) >= 1 && length(var.action_group_short_name) <= 12
    error_message = "action_group_short_name must be 1-12 characters."
  }
}

variable "resource_group_budgets" {
  description = "Monthly budget per resource group, keyed by a short name used in the budget name."
  type = map(object({
    resource_group_id = string
    amount            = number
  }))
  default = {}

  validation {
    condition     = alltrue([for b in values(var.resource_group_budgets) : b.amount > 0])
    error_message = "Every budget amount must be greater than 0."
  }
}

variable "subscription_budget_amount" {
  description = "Monthly budget for the whole subscription. null = no subscription budget."
  type        = number
  default     = null

  validation {
    condition     = var.subscription_budget_amount == null ? true : var.subscription_budget_amount > 0
    error_message = "subscription_budget_amount must be greater than 0 or null."
  }
}

variable "actual_thresholds" {
  description = "Percent of the budget actually spent that sends a notification."
  type        = list(number)
  default     = [50, 80, 100]
}

variable "forecast_thresholds" {
  description = "Percent of the budget forecast for the month that sends a notification."
  type        = list(number)
  default     = [80, 100]

  validation {
    # Azure allows at most five notifications per budget.
    condition     = length(var.actual_thresholds) + length(var.forecast_thresholds) <= 5 && alltrue([for t in concat(var.actual_thresholds, var.forecast_thresholds) : t > 0 && t <= 1000])
    error_message = "At most 5 thresholds in total (Azure limit), each between 1 and 1000 percent."
  }
}

variable "start_date" {
  description = "Budget start date, first day of a month (YYYY-MM-01T00:00:00Z). null = first day of the current month."
  type        = string
  default     = null

  validation {
    condition     = var.start_date == null ? true : can(regex("^[0-9]{4}-[0-9]{2}-01T00:00:00Z$", var.start_date))
    error_message = "start_date must be the first day of a month, for example 2027-01-01T00:00:00Z."
  }
}

variable "anomaly_alert_enabled" {
  description = "Create the subscription cost anomaly alert."
  type        = bool
  default     = true
}

variable "tags" {
  description = "Tags for the action group."
  type        = map(string)
  default     = {}
}
