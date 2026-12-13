# Fixture for the cost gate self-test (scripts/cost-self-test.sh): a pull
# request that adds a cheap scratch disk without cost tags. The increase is
# small, so only the required-tags rule can block it.

resource "azurerm_managed_disk" "scratch" {
  name                          = "disk-${local.name_prefix}-scratch"
  location                      = var.location
  resource_group_name           = azurerm_resource_group.sim.name
  storage_account_type          = "Premium_LRS"
  create_option                 = "Empty"
  disk_size_gb                  = 128
  public_network_access_enabled = false
  network_access_policy         = "DenyAll"
}
