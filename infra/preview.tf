variable "seal_preview" {
  type        = bool
  default     = false
  nullable    = false
  description = "Keep the approved gateway closed with an expired pass and no checkout bindings."
}

variable "preview_digest" {
  type        = string
  description = "SHA-256 of a separate random preview pass. Never supply the pass itself."
  sensitive   = true
  nullable    = false
  validation {
    condition     = can(regex("^[0-9a-f]{64}$", var.preview_digest)) && var.preview_digest != var.order_digest
    error_message = "The preview requires its own SHA-256 digest, independent of order authorization."
  }
}

variable "preview_start" {
  type        = string
  description = "Inclusive UTC start of the temporary preview."
  nullable    = false
}

variable "preview_end" {
  type        = string
  description = "Exclusive UTC end of the temporary preview."
  nullable    = false
}

# No execution identity, credentials, mounts, storage or application code.
resource "yandex_function" "preview" {
  folder_id         = data.yandex_resourcemanager_folder.stage.id
  name              = "academy-test-preview"
  runtime           = "python314"
  entrypoint        = "index.Handler"
  memory            = 128
  concurrency       = 1
  execution_timeout = "3"
  user_hash = sha256(jsonencode([
    filesha256("${local.site}/authorizer.zip"), var.preview_digest, var.preview_start, var.preview_end
  ]))
  environment = {
    ACADEMY_PREVIEW_DIGEST = var.preview_digest
    ACADEMY_PREVIEW_START  = var.preview_start
    ACADEMY_PREVIEW_END    = var.preview_end
  }
  content {
    zip_filename = "${local.site}/authorizer.zip"
  }
  log_options {
    disabled = true
  }
  lifecycle {
    precondition {
      condition = try(
        alltrue([for instant in [var.preview_start, var.preview_end] :
          can(regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", instant))
        ]) &&
        timecmp(var.preview_start, var.preview_end) < 0 &&
        timecmp(var.preview_end, timeadd(var.preview_start, "45m")) <= 0 &&
        (var.seal_preview ? (
          local.bound_gateway && !local.checkout && timecmp(var.preview_end, plantimestamp()) <= 0
        ) : timecmp(plantimestamp(), var.preview_end) < 0) &&
        timecmp(var.preview_start, timeadd(plantimestamp(), "45m")) <= 0, false
      )
      error_message = "Use a UTC window of at most 45 minutes. Sealing requires a bound gateway, an expired window and disabled checkout."
    }
    postcondition {
      condition     = try(trimspace(self.id) != "" && !contains(["", "0"], trimspace(self.version)), false)
      error_message = "The gateway requires a private preview authorizer."
    }
  }
}

resource "yandex_function_iam_binding" "preview" {
  function_id = yandex_function.preview.id
  role        = "functions.functionInvoker"
  members     = [local.gateway]
}

resource "yandex_function_scaling_policy" "preview" {
  function_id = yandex_function.preview.id
  policy {
    tag                  = "$latest"
    zone_instances_limit = 1
    zone_requests_limit  = 2
  }
}

locals {
  preview_security = [{ preview = [] }]
  preview_scheme = {
    type = "apiKey"
    in   = "header"
    name = "X-Academy-Preview"
    # Omitting the TTL disables decision caching, including across expiry.
    "x-yc-apigateway-authorizer" = {
      type               = "function"
      function_id        = yandex_function.preview.id
      service_account_id = yandex_iam_service_account.app["gateway"].id
    }
  }
}
