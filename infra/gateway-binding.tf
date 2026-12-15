variable "stage_gateway_id" {
  type        = string
  description = "Approved gateway ID from the isolated preview. Leave empty only for the initial placeholder origin."
  default     = ""
  nullable    = false
  validation {
    condition = (
      var.origin == "https://unconfigured.invalid" ?
      var.stage_gateway_id == "" : can(regex("^[a-z0-9]+$", var.stage_gateway_id))
    )
    error_message = "A configured origin requires the existing gateway ID from the isolated preview."
  }
}

locals {
  bound_gateway = nonsensitive(var.origin != "https://unconfigured.invalid") && var.stage_gateway_id != ""
  private_names = toset([for file in values(local.files) : lower(basename(file.name)) if file.scope == "paid"])
}

# The provider only computes id, domain and status for this check. Resolve the name within
# the verified folder so the returned ID proves membership independently of the managed spec.
data "yandex_api_gateway" "approved" {
  count     = local.bound_gateway ? 1 : 0
  folder_id = data.yandex_resourcemanager_folder.stage.id
  name      = "academy-test"
  lifecycle {
    postcondition {
      condition = try(
        self.id == var.stage_gateway_id && self.folder_id == data.yandex_resourcemanager_folder.stage.id &&
        self.name == "academy-test" &&
        (lower(self.status) == "active" || (var.seal_preview && lower(self.status) == "stopped")) &&
        "https://${self.domain}" == var.origin, false
      )
      error_message = "The approved active gateway must match the test folder, name, ID and exact HTTPS origin."
    }
  }
}

# Terraform must know every instance key during planning. A new or replacement gateway
# has no ID at that point, so a bound stage cannot silently create one. No cloud object
# is created by terraform_data.
resource "terraform_data" "existing_gateway" {
  for_each = local.bound_gateway ? toset([yandex_api_gateway.test.id]) : toset([])
  lifecycle {
    precondition {
      condition     = each.key == data.yandex_api_gateway.approved[0].id
      error_message = "The gateway recorded in stage state must match the approved gateway."
    }
  }
}
