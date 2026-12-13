# TFLint configuration. Not a dot file, so it survives a web upload; pass it
# explicitly: tflint --init --config "$PWD/config/tflint.hcl"
#             tflint --chdir infra --recursive --config "$PWD/config/tflint.hcl"

config {
  # Lint module calls too, so the root is checked with real module inputs.
  call_module_type = "local"
}

# Built-in Terraform language rules. "all" includes naming conventions,
# documented variables and outputs, and standard module structure.
plugin "terraform" {
  enabled = true
  preset  = "all"
}

# Azure-specific rules: invalid VM sizes, regions and similar mistakes that
# `terraform validate` cannot catch.
plugin "azurerm" {
  enabled = true
  version = "0.33.0"
  source  = "github.com/terraform-linters/tflint-ruleset-azurerm"
}

# Not used: prevent_destroy cannot be switched per environment, and this is
# a dev/test environment that the runbook tears down (docs/RUNBOOK.md).
rule "azurerm_resources_missing_prevent_destroy" {
  enabled = false
}
