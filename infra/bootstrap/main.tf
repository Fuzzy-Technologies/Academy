terraform {
  required_version = ">= 1.10, < 2"
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = "0.191.0"
    }
  }
}

variable "academy_cloud_id" {
  type        = string
  nullable    = false
  description = "Explicitly approved isolated Academy test cloud."
  validation {
    condition     = can(regex("^[a-z0-9]+$", var.academy_cloud_id))
    error_message = "Supply the explicit ID of the isolated Academy test cloud."
  }
}

variable "state_bucket" {
  type = string
  validation {
    condition     = can(regex("^academy-test-state-[a-z0-9]([a-z0-9-]{0,42}[a-z0-9])?$", var.state_bucket))
    error_message = "Use an Academy-only, globally unique bucket."
  }
}

provider "yandex" {
  cloud_id = var.academy_cloud_id
  endpoint = "api.cloud.yandex.net:443"
  zone     = "ru-central1-a"
}

data "yandex_resourcemanager_cloud" "stage" {
  cloud_id = var.academy_cloud_id
  lifecycle {
    postcondition {
      condition     = self.id == var.academy_cloud_id && self.name == "academy-test"
      error_message = "The selected cloud must match the approved ID and be named academy-test."
    }
  }
}

resource "yandex_resourcemanager_folder" "test" {
  cloud_id = data.yandex_resourcemanager_cloud.stage.id
  name     = "academy-test"
  lifecycle {
    prevent_destroy = true
    # Reject an existing folder outside the approved scope instead of renaming or moving it.
    ignore_changes = [name, cloud_id]
    postcondition {
      condition     = self.cloud_id == var.academy_cloud_id && self.name == "academy-test" && lower(self.status) == "active"
      error_message = "Bootstrap refuses to repurpose a folder outside the approved scope."
    }
  }
}

# Read the folder by its returned ID. Do not infer the parent from the creation request.
data "yandex_resourcemanager_folder" "stage" {
  folder_id = yandex_resourcemanager_folder.test.id
  lifecycle {
    postcondition {
      condition = (
        self.id == yandex_resourcemanager_folder.test.id && self.cloud_id == data.yandex_resourcemanager_cloud.stage.id &&
        self.name == "academy-test" && lower(self.status) == "active"
      )
      error_message = "Use the active academy-test folder in the approved Academy test cloud."
    }
  }
}

resource "yandex_storage_bucket" "state" {
  folder_id = data.yandex_resourcemanager_folder.stage.id
  bucket    = var.state_bucket
  # The provider creates private buckets. Keep anonymous reads and listing disabled.
  versioning {
    enabled = true
  }
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
  lifecycle {
    prevent_destroy = true
  }
}

# Only a container. Populate the test version outside Terraform.
resource "yandex_lockbox_secret" "test" {
  folder_id = data.yandex_resourcemanager_folder.stage.id
  name      = "academy-robokassa-test"
}

output "stage_ids" {
  value = {
    folder_id = data.yandex_resourcemanager_folder.stage.id
    secret_id = yandex_lockbox_secret.test.id
  }
}
