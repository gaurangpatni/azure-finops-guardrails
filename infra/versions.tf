terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }

  # State is local for this sample (docs/RUNBOOK.md part C runs it once from
  # Azure Cloud Shell). A team would add a backend "azurerm" block.
}

provider "azurerm" {
  # Set ARM_SUBSCRIPTION_ID (Cloud Shell: az account show --query id -o tsv).
  features {
    resource_group {
      prevent_deletion_if_contains_resources = true
    }
  }
}
