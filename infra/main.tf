# Simulation dev/test environment with FinOps guardrails.
#
#   resource group rg-sim-dev-gwc (cost-center, owner, environment tags)
#   ├── sim-environment   runner VMs + disks (the priced workload)
#   ├── log-ingestion     Log Analytics with daily cap, table plans, Syslog DCR
#   ├── start-stop        Automation runbook, hourly, by auto-shutdown tag
#   └── cost-guardrails   resource group budget, action group, anomaly alert
#   subscription
#   └── tag-policy        required tags, inheritance, auto-shutdown rule
#
# scripts/cost_estimate.py reads these files (no plan, no Azure login) and
# prices them on every pull request against config/cost-policy.yaml.

data "azurerm_subscription" "current" {}

locals {
  name_prefix = "${var.workload}-${var.environment}-${var.location_short}"

  tags = merge(var.extra_tags, {
    "cost-center" = var.cost_center
    owner         = var.owner
    environment   = var.environment
    workload      = var.workload
    "managed-by"  = "terraform"
  })
}

resource "azurerm_resource_group" "sim" {
  name     = "rg-${local.name_prefix}"
  location = var.location
  tags     = local.tags
}

module "sim_environment" {
  source = "./modules/sim-environment"

  name_prefix          = local.name_prefix
  resource_group_name  = azurerm_resource_group.sim.name
  location             = var.location
  runner_count         = var.runner_count
  runner_size          = var.runner_size
  admin_ssh_public_key = var.admin_ssh_public_key
  auto_shutdown        = var.auto_shutdown
  tags                 = local.tags
}

module "log_ingestion" {
  source = "./modules/log-ingestion"

  name_prefix         = local.name_prefix
  resource_group_name = azurerm_resource_group.sim.name
  location            = var.location
  daily_quota_gb      = var.log_daily_quota_gb
  vm_ids              = module.sim_environment.runner_ids
  tags                = local.tags
}

module "start_stop" {
  source = "./modules/start-stop"

  name_prefix         = local.name_prefix
  resource_group_name = azurerm_resource_group.sim.name
  location            = var.location
  subscription_id     = data.azurerm_subscription.current.id
  target_scopes       = [azurerm_resource_group.sim.id]
  runbook_content     = file("${path.module}/../automation/start_stop.py")
  dry_run             = var.start_stop_dry_run
  default_timezone    = var.timezone
  tags                = local.tags
}

module "cost_guardrails" {
  source = "./modules/cost-guardrails"

  name_prefix         = local.name_prefix
  resource_group_name = azurerm_resource_group.sim.name
  subscription_id     = data.azurerm_subscription.current.id
  contact_emails      = var.budget_contact_emails
  resource_group_budgets = {
    (local.name_prefix) = {
      resource_group_id = azurerm_resource_group.sim.id
      amount            = var.monthly_budget
    }
  }
  subscription_budget_amount = var.subscription_budget_amount
  anomaly_alert_enabled      = var.anomaly_alert_enabled
  tags                       = local.tags
}

module "tag_policy" {
  source = "./modules/tag-policy"

  name_prefix          = local.name_prefix
  subscription_id      = data.azurerm_subscription.current.id
  location             = var.location
  auto_shutdown_effect = var.auto_shutdown_policy_effect
  enforce              = var.policy_enforce
}
