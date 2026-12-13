# Unit tests with a mocked azurerm provider: no Azure login needed.

mock_provider "azurerm" {
  mock_resource "azurerm_monitor_action_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/actionGroups/ag-test"
    }
  }
}

variables {
  name_prefix         = "sim-test-gwc"
  resource_group_name = "rg-sim-test-gwc"
  subscription_id     = "/subscriptions/00000000-0000-0000-0000-000000000000"
  contact_emails      = ["sim-platform@example.com", "finops@example.com"]
  start_date          = "2027-01-01T00:00:00Z"
  resource_group_budgets = {
    sim-test = {
      resource_group_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-sim-test-gwc"
      amount            = 500
    }
  }
}

run "actual_and_forecast_notifications" {
  command = plan

  assert {
    condition     = output.notification_count == 5
    error_message = "Expected 50/80/100 % actual and 80/100 % forecast."
  }

  assert {
    condition     = length([for n in azurerm_consumption_budget_resource_group.this["sim-test"].notification : n if n.threshold_type == "Forecasted"]) == 2
    error_message = "Two forecast notifications."
  }

  assert {
    condition     = toset([for n in azurerm_consumption_budget_resource_group.this["sim-test"].notification : n.threshold if n.threshold_type == "Actual"]) == toset([50, 80, 100])
    error_message = "Actual thresholds must be 50, 80 and 100 percent."
  }

  assert {
    condition     = azurerm_consumption_budget_resource_group.this["sim-test"].amount == 500 && azurerm_consumption_budget_resource_group.this["sim-test"].time_grain == "Monthly"
    error_message = "Budget amount and monthly reset."
  }
}

run "notifications_go_to_the_action_group" {
  command = plan

  # A resource ID is only known after apply, so give the action group a fixed
  # one during plan to be able to compare it.
  override_resource {
    target          = azurerm_monitor_action_group.cost
    override_during = plan
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Insights/actionGroups/ag-test"
    }
  }

  assert {
    condition     = alltrue([for n in azurerm_consumption_budget_resource_group.this["sim-test"].notification : contains(n.contact_groups, azurerm_monitor_action_group.cost.id)])
    error_message = "Every notification must also go to the action group."
  }

  assert {
    condition     = length(azurerm_monitor_action_group.cost.email_receiver) == 2
    error_message = "One email receiver per contact."
  }
}

run "anomaly_alert_and_optional_subscription_budget" {
  command = plan

  variables {
    subscription_budget_amount = 2000
  }

  assert {
    condition     = length(azurerm_cost_anomaly_alert.this) == 1 && length(azurerm_cost_anomaly_alert.this[0].email_subject) <= 50
    error_message = "Anomaly alert with a subject of at most 50 characters (Azure limit)."
  }

  assert {
    condition     = length(azurerm_consumption_budget_subscription.this) == 1 && azurerm_consumption_budget_subscription.this[0].amount == 2000
    error_message = "Subscription budget when an amount is given."
  }
}

run "no_subscription_budget_by_default" {
  command = plan

  assert {
    condition     = length(azurerm_consumption_budget_subscription.this) == 0
    error_message = "No subscription budget unless asked for."
  }
}

run "rejects_more_than_five_notifications" {
  command = plan

  variables {
    forecast_thresholds = [50, 80, 100]
  }

  expect_failures = [var.forecast_thresholds]
}

run "rejects_mid_month_start" {
  command = plan

  variables {
    start_date = "2027-01-15T00:00:00Z"
  }

  expect_failures = [var.start_date]
}

run "rejects_bad_email" {
  command = plan

  variables {
    contact_emails = ["not-an-email"]
  }

  expect_failures = [var.contact_emails]
}
