# Budgets and cost anomaly alerts. They do not stop spending: they tell the
# owners early, while there is still time to act within the month.
#
#   action group (email)            <- every budget notification
#   resource group budgets          50 / 80 / 100 % actual, 80 / 100 % forecast
#   subscription budget (optional)  same thresholds
#   cost anomaly alert              daily anomaly detection on the subscription

terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

locals {
  start_date = coalesce(var.start_date, formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp()))

  notifications = concat(
    [for t in var.actual_thresholds : { threshold = t, type = "Actual" }],
    [for t in var.forecast_thresholds : { threshold = t, type = "Forecasted" }],
  )
}

resource "azurerm_monitor_action_group" "cost" {
  name                = "ag-${var.name_prefix}-cost"
  resource_group_name = var.resource_group_name
  short_name          = var.action_group_short_name
  tags                = var.tags

  dynamic "email_receiver" {
    for_each = toset(var.contact_emails)

    content {
      name                    = "email-${index(var.contact_emails, email_receiver.value) + 1}"
      email_address           = email_receiver.value
      use_common_alert_schema = true
    }
  }
}

resource "azurerm_consumption_budget_resource_group" "this" {
  for_each = var.resource_group_budgets

  name              = "budget-${each.key}"
  resource_group_id = each.value.resource_group_id
  amount            = each.value.amount
  time_grain        = "Monthly"

  time_period {
    start_date = local.start_date
  }

  dynamic "notification" {
    for_each = local.notifications

    content {
      enabled        = true
      threshold      = notification.value.threshold
      threshold_type = notification.value.type
      operator       = "GreaterThanOrEqualTo"
      contact_emails = var.contact_emails
      contact_groups = [azurerm_monitor_action_group.cost.id]
    }
  }

  lifecycle {
    # The start date is fixed at first apply; later plans must not move it.
    ignore_changes = [time_period]
  }
}

resource "azurerm_consumption_budget_subscription" "this" {
  count = var.subscription_budget_amount == null ? 0 : 1

  name            = "budget-${var.name_prefix}-subscription"
  subscription_id = var.subscription_id
  amount          = var.subscription_budget_amount
  time_grain      = "Monthly"

  time_period {
    start_date = local.start_date
  }

  dynamic "notification" {
    for_each = local.notifications

    content {
      enabled        = true
      threshold      = notification.value.threshold
      threshold_type = notification.value.type
      operator       = "GreaterThanOrEqualTo"
      contact_emails = var.contact_emails
      contact_groups = [azurerm_monitor_action_group.cost.id]
    }
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}

resource "azurerm_cost_anomaly_alert" "this" {
  count = var.anomaly_alert_enabled ? 1 : 0

  name            = "anomaly-${var.name_prefix}"
  display_name    = "Cost anomaly: ${var.name_prefix}"
  subscription_id = var.subscription_id
  email_addresses = var.contact_emails
  email_subject   = substr("Cost anomaly detected: ${var.name_prefix}", 0, 50)
  message         = "Azure Cost Management found unusual daily spend. Check the cost analysis for this subscription."
}
