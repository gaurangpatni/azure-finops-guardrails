variable "name_prefix" {
  description = "Prefix for resource names, for example sim-dev-gwc."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{3,24}$", var.name_prefix))
    error_message = "name_prefix must be 3-24 lowercase letters, digits or hyphens."
  }
}

variable "resource_group_name" {
  description = "Resource group that holds the environment."
  type        = string
}

variable "location" {
  description = "Azure region."
  type        = string
}

variable "address_space" {
  description = "Address space of the environment's virtual network (/24 or larger)."
  type        = string
  default     = "10.42.0.0/24"

  validation {
    condition     = can(cidrhost(var.address_space, 0)) && tonumber(split("/", var.address_space)[1]) <= 24
    error_message = "address_space must be a valid CIDR block of /24 or larger."
  }
}

variable "runner_count" {
  description = "Number of simulation runner VMs."
  type        = number
  default     = 2

  validation {
    condition     = var.runner_count >= 0 && var.runner_count <= 20 && floor(var.runner_count) == var.runner_count
    error_message = "runner_count must be a whole number between 0 and 20."
  }
}

variable "runner_size" {
  description = "VM size of each runner."
  type        = string
  default     = "Standard_D4s_v5"
}

variable "os_disk_size_gb" {
  description = "OS disk size in GiB (Standard SSD)."
  type        = number
  default     = 64
}

variable "data_disk_size_gb" {
  description = "Scenario data disk size in GiB (Premium SSD)."
  type        = number
  default     = 128
}

variable "admin_username" {
  description = "Local admin user name (SSH key only, no password)."
  type        = string
  default     = "simops"
}

variable "admin_ssh_public_key" {
  description = "SSH public key for the admin user (OpenSSH format)."
  type        = string

  validation {
    condition     = can(regex("^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256) ", var.admin_ssh_public_key))
    error_message = "admin_ssh_public_key must be an OpenSSH public key (ssh-ed25519, ssh-rsa or ecdsa-sha2-nistp256)."
  }
}

variable "encryption_at_host_enabled" {
  description = "Encrypt temp disks and caches on the host. Needs the EncryptionAtHost feature registered on the subscription."
  type        = bool
  default     = true
}

variable "auto_shutdown" {
  description = "Value of the auto-shutdown tag on runners: weekdays-HH-HH, daily-HH-HH (stop hour, start hour) or never."
  type        = string
  default     = "weekdays-19-08"

  validation {
    condition     = can(regex("^((weekdays|daily)-([01][0-9]|2[0-3])-([01][0-9]|2[0-3])|never)$", var.auto_shutdown))
    error_message = "auto_shutdown must be weekdays-HH-HH, daily-HH-HH (stop hour, start hour, 00-23) or never."
  }
}

variable "tags" {
  description = "Tags for every resource. Must include cost-center, owner and environment."
  type        = map(string)

  validation {
    condition     = alltrue([for t in ["cost-center", "owner", "environment"] : contains(keys(var.tags), t)])
    error_message = "tags must include cost-center, owner and environment."
  }
}
