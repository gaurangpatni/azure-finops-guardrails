# Fixture for the cost gate self-test (scripts/cost-self-test.sh): a pull
# request that adds a batch pool of four large runners that never shut down.
# Copied into a temporary copy of infra/; never applied. The gate must block
# it: the monthly increase is above max_monthly_increase and the total is
# above the budget.

module "batch_pool" {
  source = "./modules/sim-environment"

  name_prefix          = "${local.name_prefix}-batch"
  resource_group_name  = azurerm_resource_group.sim.name
  location             = var.location
  address_space        = "10.43.0.0/24"
  runner_count         = 4
  runner_size          = "Standard_D8s_v5"
  admin_ssh_public_key = var.admin_ssh_public_key
  auto_shutdown        = "never"
  tags                 = local.tags
}
