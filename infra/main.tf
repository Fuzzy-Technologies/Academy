variable "folder_id" { type = string }
variable "secret_id" { type = string }
variable "secret_version_id" { type = string }
variable "origin" {
  type    = string
  default = "https://unconfigured.invalid"
  validation {
    condition     = can(regex("^https://([a-z0-9-]+[.])+[a-z]+$", var.origin))
    error_message = "Expected an exact HTTPS test origin without trailing slash."
  }
}

provider "yandex" {
  folder_id = var.folder_id
}

data "yandex_resourcemanager_folder" "stage" {
  folder_id = var.folder_id
}

resource "yandex_iam_service_account" "app" {
  for_each  = toset(["gateway", "api"])
  folder_id = var.folder_id
  name      = "academy-test-${each.key}"
  lifecycle {
    precondition {
      condition     = data.yandex_resourcemanager_folder.stage.name == "academy-test"
      error_message = "Only the isolated academy-test folder is supported."
    }
  }
}

locals {
  site   = "${path.module}/../build"
  reader = { public = "gateway", paid = "api" }
  files = merge([for scope in keys(local.reader) : {
    for name in fileset("${local.site}/${scope}", "**") :
    "${scope}/${name}" => { scope = scope, name = name }
  }]...)
  types = {
    woff2 = "font/woff2", webp = "image/webp", txt = "text/plain"
    html  = "text/html; charset=utf-8", js = "text/javascript; charset=utf-8", svg = "image/svg+xml",
    css   = "text/css", json = "application/json", ipynb = "application/x-ipynb+json", bin = "application/octet-stream"
  }
  api     = "serviceAccount:${yandex_iam_service_account.app["api"].id}"
  gateway = "serviceAccount:${yandex_iam_service_account.app["gateway"].id}"
}

resource "yandex_storage_bucket" "content" {
  for_each  = local.reader
  folder_id = yandex_iam_service_account.app[each.value].folder_id
  bucket    = "academy-test-${var.folder_id}-${each.key}"
  acl       = "private"
  anonymous_access_flags {
    read        = false
    list        = false
    config_read = false
  }
}

resource "yandex_storage_object" "file" {
  for_each     = local.files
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
  secret_id = var.secret_id
}

resource "yandex_lockbox_secret_iam_binding" "read" {
  secret_id = var.secret_id
  role      = "lockbox.payloadViewer"
  members   = [local.api]
  lifecycle {
    precondition {
      condition     = data.yandex_lockbox_secret.test.folder_id == var.folder_id && data.yandex_lockbox_secret.test.name == "academy-robokassa-test"
      error_message = "Use only the dedicated Academy test secret from bootstrap."
    }
  }
}

resource "yandex_logging_group" "errors" {
  name      = "academy-test-errors"
  folder_id = yandex_iam_service_account.app["api"].folder_id
}

resource "yandex_function" "api" {
  folder_id          = var.folder_id
  name               = "academy-test-api"
  runtime            = "python314"
  entrypoint         = "index.Handler"
  memory             = 256
  execution_timeout  = "15"
  service_account_id = yandex_iam_service_account.app["api"].id
  user_hash          = filesha256("${local.site}/function.zip")
  environment = {
    ACADEMY_YDB              = yandex_ydb_database_serverless.rights.ydb_full_endpoint
    ACADEMY_ORIGIN           = var.origin
    YDB_METADATA_CREDENTIALS = "1"
  }
  content {
    zip_filename = "${local.site}/function.zip"
  }
  dynamic "secrets" {
    for_each = toset(["LOGIN", "FIRST", "SECOND"])
    content {
      id                   = var.secret_id
      version_id           = var.secret_version_id
      key                  = secrets.value
      environment_variable = "ROBO_TEST_${secrets.value}"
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
    min_level    = "ERROR"
    log_group_id = yandex_logging_group.errors.id
  }
  depends_on = [yandex_lockbox_secret_iam_binding.read, yandex_storage_bucket_iam_binding.read, yandex_ydb_table.records]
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
  static_paths = { for name in setunion(fileset("${local.site}/public", "*"), toset([""])) :
    "/${name}" => {
      get = {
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
  folder_id = var.folder_id
  name      = "academy-test"
  log_options {
    disabled = true
  }
  spec = jsonencode({
    openapi = "3.0.0"
    info    = { title = "Academy test", version = "0.1.0" }
    paths = merge(local.static_paths, {
      "/api/{path+}" = {
        parameters = [{ name = "path", in = "path", required = true, schema = { type = "string" } }]
        get        = local.api_operation
        post       = local.api_operation
      }
      "/success" = { get = local.api_operation, post = local.api_operation }
      "/fail"    = { get = local.api_operation, post = local.api_operation }
    })
  })
  depends_on = [yandex_storage_object.file, yandex_function_iam_binding.invoke]
}

output "test_domain" { value = yandex_api_gateway.test.domain }
output "api_identity" { value = yandex_iam_service_account.app["api"].id }
