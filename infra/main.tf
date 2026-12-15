variable "academy_cloud_id" {
  type        = string
  nullable    = false
  description = "Explicitly approved isolated Academy test cloud."
  validation {
    condition     = can(regex("^[a-z0-9]+$", var.academy_cloud_id))
    error_message = "Supply the explicit ID of the isolated Academy test cloud."
  }
}
variable "folder_id" {
  type     = string
  nullable = false
  validation {
    condition     = can(regex("^[a-z0-9]+$", var.folder_id))
    error_message = "Supply the explicit ID of the isolated Academy test folder."
  }
}
variable "secret_id" {
  type     = string
  default  = ""
  nullable = false
}
variable "secret_version_id" {
  type        = string
  description = "Leave empty to deploy a locked preview without merchant credentials."
  default     = ""
  nullable    = false
  validation {
    condition     = var.secret_version_id == "" || (local.bound_gateway && trimspace(var.secret_id) != "")
    error_message = "Test checkout requires the existing gateway and the dedicated test secret."
  }
}
variable "order_start" {
  type        = string
  default     = ""
  description = "UTC start of a 15-minute order window, in YYYY-MM-DDThh:mm:ssZ format."
}

variable "order_digest" {
  type        = string
  default     = ""
  description = "SHA-256 of a fresh per-run invitation. Never supply the invitation itself."
}

variable "recovery_sender" {
  type        = string
  description = "Verified Postbox sender in this folder. Empty disables email recovery."
  default     = ""
  validation {
    condition     = var.recovery_sender == "" || can(regex("^[^ @]+@[^ @]+[.][^ @]+$", var.recovery_sender))
    error_message = "Use an address on a verified Postbox domain."
  }
}
variable "origin" {
  type      = string
  default   = "https://unconfigured.invalid"
  sensitive = true
  nullable  = false
  validation {
    condition = var.origin == "https://unconfigured.invalid" || can(regex(
      "^https://([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?[.]){1,2}apigw[.]yandexcloud[.]net$", var.origin
    ))
    error_message = "Expected the exact HTTPS origin of the isolated test gateway."
  }
}

provider "yandex" {
  cloud_id  = var.academy_cloud_id
  folder_id = var.folder_id
  endpoint  = "api.cloud.yandex.net:443"
  zone      = "ru-central1-a"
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

data "yandex_resourcemanager_folder" "stage" {
  folder_id = var.folder_id
  lifecycle {
    postcondition {
      condition = (
        self.id == var.folder_id && self.cloud_id == data.yandex_resourcemanager_cloud.stage.id &&
        self.name == "academy" && lower(self.status) == "active"
      )
      error_message = "Use the active academy folder in the approved academy-test cloud."
    }
  }
}

resource "yandex_iam_service_account" "app" {
  for_each  = toset(["gateway", "api"])
  folder_id = data.yandex_resourcemanager_folder.stage.id
  name      = "academy-test-${each.key}"
}

locals {
  checkout     = local.bound_gateway && var.secret_version_id != ""
  mail_enabled = local.checkout && var.recovery_sender != ""
  site         = "${path.module}/../build"
  reader       = { public = "gateway", paid = "api" }
  files = merge([for scope in keys(local.reader) : {
    for name in fileset("${local.site}/${scope}", "**") :
    "${scope}/${name}" => { scope = scope, name = name }
  }]...)
  types = {
    woff2 = "font/woff2", webp = "image/webp", txt = "text/plain", ico = "image/x-icon"
    html  = "text/html; charset=utf-8", js = "text/javascript; charset=utf-8", svg = "image/svg+xml",
    css   = "text/css", json = "application/json", ipynb = "application/x-ipynb+json", bin = "application/octet-stream"
  }
  api     = "serviceAccount:${yandex_iam_service_account.app["api"].id}"
  gateway = "serviceAccount:${yandex_iam_service_account.app["gateway"].id}"
}

resource "yandex_kms_symmetric_key" "materials" {
  folder_id         = yandex_iam_service_account.app["api"].folder_id
  name              = "academy-test-materials"
  default_algorithm = "AES_256"
  lifecycle {
    prevent_destroy = true
  }
}

resource "yandex_kms_symmetric_key_iam_binding" "decrypt" {
  symmetric_key_id = yandex_kms_symmetric_key.materials.id
  role             = "kms.keys.decrypter"
  members          = [local.api]
}

resource "yandex_storage_bucket" "content" {
  for_each  = local.reader
  folder_id = yandex_iam_service_account.app[each.value].folder_id
  bucket    = "academy-test-${var.folder_id}-${each.key}"
  # The provider creates private buckets. Keep anonymous reads and listing disabled.
  dynamic "server_side_encryption_configuration" {
    for_each = each.key == "paid" ? [1] : []
    content {
      rule {
        apply_server_side_encryption_by_default {
          kms_master_key_id = yandex_kms_symmetric_key.materials.id
          sse_algorithm     = "aws:kms"
        }
      }
    }
  }
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
}

resource "yandex_storage_object" "file" {
  for_each = local.files
  lifecycle {
    precondition {
      condition = each.value.scope != "public" || (
        !contains(["preview.js", "server.json", "gateway.json", "function.zip", "authorizer.zip"], lower(basename(each.value.name))) &&
        !can(regex("(^|/)(practice|api)(/|$)", lower(each.value.name))) &&
        !contains(local.private_names, lower(basename(each.value.name)))
      )
      error_message = "The public build contains a restricted name, reserved directory or static preview artifact."
    }
  }
  bucket       = yandex_storage_bucket.content[each.value.scope].bucket
  key          = each.value.name
  source       = "${local.site}/${each.key}"
  source_hash  = filemd5("${local.site}/${each.key}")
  content_type = local.types[reverse(split(".", each.value.name))[0]]
  acl          = "private"
}

resource "yandex_storage_bucket_iam_binding" "read" {
  for_each = local.reader
  bucket   = yandex_storage_bucket.content[each.key].bucket
  role     = "storage.viewer"
  members  = ["serviceAccount:${yandex_iam_service_account.app[each.value].id}"]
}

resource "yandex_ydb_database_serverless" "rights" {
  folder_id           = yandex_iam_service_account.app["api"].folder_id
  name                = "academy-test-rights"
  deletion_protection = true
  serverless_database {
    provisioned_rcu_limit       = 0
    enable_throttling_rcu_limit = true
    throttling_rcu_limit        = 20
  }
}

resource "yandex_ydb_table" "records" {
  path              = "records"
  connection_string = yandex_ydb_database_serverless.rights.ydb_full_endpoint
  column {
    name     = "k"
    type     = "Utf8"
    not_null = true
  }
  column {
    name = "v"
    type = "Utf8"
  }
  primary_key = ["k"]
}

# Connect/describe only. The table owner must grant row-level operations on records.
resource "yandex_ydb_database_iam_binding" "connect" {
  database_id = yandex_ydb_database_serverless.rights.id
  role        = "ydb.auditor"
  members     = [local.api]
}

# Metadata only. Never read a payload data source from Terraform.
data "yandex_lockbox_secret" "test" {
  count      = local.checkout ? 1 : 0
  secret_id  = var.secret_id
  depends_on = [data.yandex_api_gateway.approved]
}

resource "yandex_lockbox_secret_iam_binding" "read" {
  count     = local.checkout ? 1 : 0
  secret_id = var.secret_id
  role      = "lockbox.payloadViewer"
  members   = [local.api]
  lifecycle {
    precondition {
      condition     = data.yandex_lockbox_secret.test[0].folder_id == var.folder_id && data.yandex_lockbox_secret.test[0].name == "academy-robokassa-test"
      error_message = "Use only the dedicated Academy test secret from bootstrap."
    }
  }
}

locals {
  # Cloud Functions rejects empty values even if the corresponding feature is disabled.
  api_environment = merge(
    {
      ACADEMY_YDB              = yandex_ydb_database_serverless.rights.ydb_full_endpoint
      ACADEMY_ORIGIN           = var.origin
      ACADEMY_CHECKOUT         = local.checkout ? "robokassa-test" : "disabled"
      YDB_METADATA_CREDENTIALS = "1"
    },
    local.checkout ? {
      ACADEMY_ORDER_START  = var.order_start
      ACADEMY_ORDER_DIGEST = var.order_digest
    } : {},
    local.mail_enabled ? { ACADEMY_SENDER = var.recovery_sender } : {}
  )
}

resource "yandex_function" "api" {
  folder_id          = data.yandex_resourcemanager_folder.stage.id
  name               = "academy-test-api"
  runtime            = "python314"
  entrypoint         = "index.Handler"
  memory             = 256
  concurrency        = 1
  execution_timeout  = "15"
  service_account_id = yandex_iam_service_account.app["api"].id
  user_hash = sha256(jsonencode([
    filesha256("${local.site}/function.zip"), local.api_environment,
    local.checkout ? [var.secret_id, var.secret_version_id] : []
  ]))
  lifecycle {
    precondition {
      condition = !local.checkout || (
        var.origin != "https://unconfigured.invalid" &&
        can(regex("^[a-f0-9]{64}$", var.order_digest)) &&
        can(regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$", var.order_start)) &&
        try(timecmp(var.preview_start, var.order_start) <= 0 &&
          timecmp(timeadd(var.order_start, "15m"), var.preview_end) <= 0 &&
          timecmp(var.order_start, timeadd(plantimestamp(), "15m")) <= 0 &&
        timecmp(plantimestamp(), timeadd(var.order_start, "15m")) < 0, false)
      )
      error_message = "Test checkout requires the isolated gateway, an invitation digest and a current UTC window."
    }
    postcondition {
      condition     = try(!contains(["", "0"], trimspace(self.version)), false)
      error_message = "The API must have a published function version before it can serve traffic."
    }
  }
  environment = local.api_environment
  content {
    zip_filename = "${local.site}/function.zip"
  }
  dynamic "secrets" {
    for_each = local.checkout ? merge({
      LOGIN = "ROBO_TEST_LOGIN", FIRST = "ROBO_TEST_FIRST", SECOND = "ROBO_TEST_SECOND"
    }, local.mail_enabled ? { MAIL_KEY = "ACADEMY_MAIL_KEY" } : {}) : {}
    content {
      id                   = var.secret_id
      version_id           = var.secret_version_id
      key                  = secrets.key
      environment_variable = secrets.value
    }
  }
  mounts {
    name = "paid"
    mode = "ro"
    object_storage {
      bucket = yandex_storage_bucket.content["paid"].bucket
    }
  }
  log_options {
    disabled = true
  }
  depends_on = [
    yandex_lockbox_secret_iam_binding.read, yandex_storage_bucket_iam_binding.read,
    yandex_ydb_table.records, yandex_ydb_database_iam_binding.connect, yandex_kms_symmetric_key_iam_binding.decrypt
  ]
}

resource "yandex_function_iam_binding" "invoke" {
  function_id = yandex_function.api.id
  role        = "functions.functionInvoker"
  members     = [local.gateway]
}

locals {
  api_operation = {
    responses = { default = { description = "Academy API" } }
    "x-yc-apigateway-integration" = {
      type                   = "cloud_functions"
      function_id            = yandex_function.api.id
      service_account_id     = yandex_iam_service_account.app["gateway"].id
      payload_format_version = "1.0"
    }
  }
  checkout_paths = ["/api/result", "/success", "/fail", "/api/zero/order"]
  api_paths = {
    for path, methods in jsondecode(file("${local.site}/gateway.json")) :
    path => { for method in methods : method => merge(local.api_operation, {
      security = local.checkout && path == "/api/result" && method == "post" ? [] : local.preview_security
    }) }
    if(local.mail_enabled || !can(regex("/(mail|verify|unlink)$", path))) &&
    (local.checkout || !contains(local.checkout_paths, path))
  }
  static_paths = { for name in setunion(fileset("${local.site}/public", "**"), toset([""])) :
    "/${name}" => {
      get = {
        security  = local.preview_security
        responses = { "200" = { description = "Public asset" } }
        "x-yc-apigateway-integration" = {
          type               = "object_storage"
          bucket             = yandex_storage_bucket.content["public"].bucket
          object             = name == "" ? "index.html" : name
          service_account_id = yandex_iam_service_account.app["gateway"].id
        }
      }
    }
  }
}

resource "yandex_api_gateway" "test" {
  folder_id = data.yandex_resourcemanager_folder.stage.id
  name      = "academy-test"
  lifecycle {
    postcondition {
      condition = !local.bound_gateway || (
        self.id == var.stage_gateway_id && "https://${self.domain}" == var.origin
      )
      error_message = "Keep the approved gateway when configuring the stage origin."
    }
    precondition {
      condition = (
        length(setintersection(keys(local.static_paths), local.checkout_paths)) == 0 &&
        (local.checkout ? try(
          one(keys(local.api_paths["/api/result"])) == "post" &&
          one(keys(local.api_paths["/api/zero/order"])) == "post", false
        ) : length(setintersection(keys(local.api_paths), local.checkout_paths)) == 0)
      )
      error_message = "Preview excludes checkout routes. Test orders and notifications require exact POST operations."
    }
  }
  log_options {
    disabled = true
  }
  spec = jsonencode({
    openapi = "3.0.0"
    "x-yc-apigateway" = {
      smartWebSecurity = {
        securityProfileId = yandex_sws_security_profile.stage.id
      }
    }
    components = { securitySchemes = { preview = local.preview_scheme } }
    info       = { title = "Academy test", version = "0.1.0" }
    paths      = merge(local.static_paths, local.api_paths)
  })
  depends_on = [
    yandex_storage_object.file,
    yandex_function_iam_binding.invoke, yandex_function_scaling_policy.stage,
    yandex_function_iam_binding.preview, yandex_function_scaling_policy.preview
  ]
}

output "test_domain" {
  value     = yandex_api_gateway.test.domain
  sensitive = true
}
output "test_gateway_id" {
  value     = yandex_api_gateway.test.id
  sensitive = true
}
output "api_identity" { value = yandex_iam_service_account.app["api"].id }
