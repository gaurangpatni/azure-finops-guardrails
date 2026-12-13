# Required cost tags, enforced by Azure Policy for every caller (Terraform,
# CLI, portal). The pull request gate checks the Terraform code; Policy
# checks the live subscription.
#
#   built-in  "Require a tag on resource groups"            deny, one per required tag
#   built-in  "Inherit a tag from the resource group if missing"  modify, one per required tag
#   custom    "Allowed values for the environment tag"       deny
#   custom    "Non-production compute needs a valid auto-shutdown tag"  audit or deny
#
# Built-in IDs checked against github.com/Azure/azure-policy,
# built-in-policies/policyDefinitions/Tags (commit ef6a0f9, 2026-11-23).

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
  builtin = {
    # "Require a tag on resource groups" (deny, mode All).
    require_tag_on_rg = "/providers/Microsoft.Authorization/policyDefinitions/96670d01-0a4d-4649-9c89-2d3abc0a5025"

    # "Inherit a tag from the resource group if missing" (modify, mode Indexed).
    inherit_tag_from_rg = "/providers/Microsoft.Authorization/policyDefinitions/ea3f2387-9b95-492a-a190-fcdc54f7b070"
  }

  # Resource types the start/stop runbook can deallocate or stop.
  schedulable_types = [
    "Microsoft.Compute/virtualMachines",
    "Microsoft.ContainerService/managedClusters",
    "Microsoft.DBforPostgreSQL/flexibleServers",
  ]
}

resource "azurerm_subscription_policy_assignment" "require_tag_on_rg" {
  for_each = toset(var.required_tags)

  name                 = "${var.name_prefix}-require-${each.value}"
  display_name         = "Require tag '${each.value}' on resource groups"
  subscription_id      = var.subscription_id
  policy_definition_id = local.builtin.require_tag_on_rg
  enforce              = var.enforce

  parameters = jsonencode({
    tagName = { value = each.value }
  })

  non_compliance_message {
    content = "Resource groups must have the '${each.value}' tag (used for cost allocation)."
  }
}

resource "azurerm_subscription_policy_assignment" "inherit_tag_from_rg" {
  for_each = toset(var.required_tags)

  name                 = "${var.name_prefix}-inherit-${each.value}"
  display_name         = "Inherit tag '${each.value}' from the resource group if missing"
  subscription_id      = var.subscription_id
  policy_definition_id = local.builtin.inherit_tag_from_rg
  enforce              = var.enforce
  # A modify effect needs a managed identity, and the identity needs a location.
  location = var.location

  parameters = jsonencode({
    tagName = { value = each.value }
  })

  identity {
    type = "SystemAssigned"
  }
}

# The modify assignments only change tags, so their identities get Tag
# Contributor rather than the Contributor role the definition lists.
resource "azurerm_role_assignment" "inherit_tag_from_rg" {
  for_each = toset(var.required_tags)

  scope                = var.subscription_id
  role_definition_name = "Tag Contributor"
  principal_id         = azurerm_subscription_policy_assignment.inherit_tag_from_rg[each.value].identity[0].principal_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_policy_definition" "environment_values" {
  name         = "${var.name_prefix}-environment-tag-values"
  display_name = "Allowed values for the environment tag"
  description  = "Denies a resource group whose environment tag is not one of the allowed values."
  policy_type  = "Custom"
  mode         = "All"

  metadata = jsonencode({ category = "Tags" })

  parameters = jsonencode({
    allowedValues = {
      type     = "Array"
      metadata = { displayName = "Allowed environment values" }
    }
  })

  policy_rule = jsonencode({
    "if" = {
      allOf = [
        { field = "type", equals = "Microsoft.Resources/subscriptions/resourceGroups" },
        { field = "tags['environment']", exists = "true" },
        { field = "tags['environment']", notIn = "[parameters('allowedValues')]" },
      ]
    }
    "then" = { effect = "deny" }
  })
}

resource "azurerm_subscription_policy_assignment" "environment_values" {
  name                 = "${var.name_prefix}-environment-values"
  display_name         = "Allowed values for the environment tag"
  subscription_id      = var.subscription_id
  policy_definition_id = azurerm_policy_definition.environment_values.id
  enforce              = var.enforce

  parameters = jsonencode({
    allowedValues = { value = var.environment_values }
  })

  non_compliance_message {
    content = "The environment tag must be one of: ${join(", ", var.environment_values)}."
  }
}

resource "azurerm_policy_definition" "auto_shutdown" {
  name         = "${var.name_prefix}-auto-shutdown-tag"
  display_name = "Non-production compute needs a valid auto-shutdown tag"
  description  = "VMs, AKS clusters and PostgreSQL flexible servers outside production must say when they are switched off: weekdays-HH-HH, daily-HH-HH or never."
  policy_type  = "Custom"
  mode         = "Indexed"

  metadata = jsonencode({ category = "Tags" })

  parameters = jsonencode({
    effect = {
      type          = "String"
      allowedValues = ["Audit", "Deny", "Disabled"]
      defaultValue  = "Audit"
      metadata      = { displayName = "Effect" }
    }
    nonProductionValues = {
      type     = "Array"
      metadata = { displayName = "environment tag values that count as non-production" }
    }
  })

  policy_rule = jsonencode({
    "if" = {
      allOf = [
        { field = "type", "in" = local.schedulable_types },
        { field = "tags['environment']", "in" = "[parameters('nonProductionValues')]" },
        {
          anyOf = [
            { field = "tags['auto-shutdown']", exists = "false" },
            {
              allOf = [
                { field = "tags['auto-shutdown']", notMatch = "weekdays-##-##" },
                { field = "tags['auto-shutdown']", notMatch = "daily-##-##" },
                { field = "tags['auto-shutdown']", notEquals = "never" },
              ]
            },
          ]
        },
      ]
    }
    "then" = { effect = "[parameters('effect')]" }
  })
}

resource "azurerm_subscription_policy_assignment" "auto_shutdown" {
  name                 = "${var.name_prefix}-auto-shutdown-tag"
  display_name         = "Non-production compute needs a valid auto-shutdown tag"
  subscription_id      = var.subscription_id
  policy_definition_id = azurerm_policy_definition.auto_shutdown.id
  enforce              = var.enforce

  parameters = jsonencode({
    effect              = { value = var.auto_shutdown_effect }
    nonProductionValues = { value = var.non_production_values }
  })

  non_compliance_message {
    content = "Non-production compute needs an auto-shutdown tag: weekdays-HH-HH, daily-HH-HH (stop hour, start hour) or never."
  }
}
