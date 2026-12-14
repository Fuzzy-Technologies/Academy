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
  description = "Explicitly approved isolated Academy cloud, never the journal folder."
}

variable "state_bucket" {
  type = string
  validation {
    condition     = startswith(var.state_bucket, "academy-test-state-")
    error_message = "Use an Academy-only, globally unique bucket."
  }
}

provider "yandex" {
  cloud_id = var.academy_cloud_id
  endpoint = "api.cloud.yandex.net:443"
  zone     = "ru-central1-a"
}

resource "yandex_resourcemanager_folder" "test" {
  cloud_id = var.academy_cloud_id
  name     = "academy-test"
  lifecycle {
    prevent_destroy = true
  }
}

resource "yandex_storage_bucket" "state" {
  folder_id = yandex_resourcemanager_folder.test.id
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
  folder_id = yandex_resourcemanager_folder.test.id
  name      = "academy-robokassa-test"
}

output "stage_ids" {
  value = {
    folder_id = yandex_resourcemanager_folder.test.id
    secret_id = yandex_lockbox_secret.test.id
  }
}
