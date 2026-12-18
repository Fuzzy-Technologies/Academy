# The provider only supplies synthetic metadata. Evaluate all rules on simulated plans.
mock_provider "yandex" {
  override_during = plan
  mock_data "yandex_resourcemanager_cloud" {
    defaults = { id = "democloud", name = "academy-test" }
  }
  mock_data "yandex_resourcemanager_folder" {
    defaults = { id = "demofolder", cloud_id = "democloud", name = "academy", status = "active" }
  }
  mock_data "yandex_lockbox_secret" {
    defaults = { folder_id = "demofolder", name = "academy-robokassa-test" }
  }
  mock_data "yandex_api_gateway" {
    defaults = { id = "testgateway", status = "active", domain = "fixture.apigw.yandexcloud.net" }
  }
  mock_resource "yandex_api_gateway" {
    defaults = { id = "testgateway", domain = "fixture.apigw.yandexcloud.net" }
  }
  mock_resource "yandex_ydb_database_serverless" {
    defaults = { ydb_full_endpoint = "grpcs://db.example.invalid:2135/?database=/fixture" }
  }
  mock_resource "yandex_function" {
    defaults = { id = "testfunction", version = "fixtureversion" }
  }
  mock_resource "yandex_sws_advanced_rate_limiter_profile" {
    defaults = { id = "testlimit" }
  }
  mock_resource "yandex_sws_security_profile" {
    defaults = { id = "testsecurity" }
  }
}

override_resource {
  override_during = plan
  target          = yandex_function.preview
  values          = { id = "gatekeeper", version = "fixtureversion" }
}

override_resource {
  override_during = plan
  target          = yandex_iam_service_account.app["api"]
  values          = { id = "testapi" }
}

override_resource {
  override_during = plan
  target          = yandex_iam_service_account.app["gateway"]
  values          = { id = "testgatewayidentity" }
}

variables {
  academy_cloud_id = "democloud"
  folder_id        = "demofolder"
  secret_id        = "fixture"
  stage_ipv4       = "192.0.2.10"
  stage_gateway_id = "testgateway"
  origin           = "https://fixture.apigw.yandexcloud.net"
  order_digest     = sha256("synthetic")
  order_start      = timestamp()
  preview_digest   = sha256("synthetic preview")
  preview_start    = timestamp()
  preview_end      = timeadd(timestamp(), "40m")
}

run "private_preview" {
  command = plan
  assert {
    condition = (
      jsondecode(yandex_api_gateway.test.spec).components.securitySchemes == {
        preview = {
          type = "apiKey", in = "header", name = "X-Academy-Preview"
          "x-yc-apigateway-authorizer" = {
            type = "function", function_id = "gatekeeper", service_account_id = "testgatewayidentity"
          }
        }
      } &&
      alltrue(flatten([for operations in values(jsondecode(yandex_api_gateway.test.spec).paths) : [
        for operation in values(operations) : operation.security == [{ preview = [] }]
      ]]))
    )
    error_message = "Every preview operation requires exactly one uncached header authorizer."
  }
  assert {
    condition = (
      yandex_function.preview.service_account_id == null &&
      length(yandex_function.preview.mounts) == 0 && length(yandex_function.preview.secrets) == 0 &&
      one(yandex_function.preview.log_options).disabled && one(yandex_api_gateway.test.log_options).disabled &&
      one(yandex_function.api.log_options).disabled &&
      yandex_function.preview.user_hash == sha256(jsonencode([
        filesha256("${local.site}/authorizer.zip"), var.preview_digest, var.preview_start, var.preview_end
      ])) &&
      yandex_function.api.service_account_id == "testapi" &&
      one(yandex_function_iam_binding.invoke.members) == "serviceAccount:testgatewayidentity" &&
      one(yandex_storage_bucket_iam_binding.read["public"].members) == "serviceAccount:testgatewayidentity" &&
      one(yandex_storage_bucket_iam_binding.read["paid"].members) == "serviceAccount:testapi" &&
      one(yandex_kms_symmetric_key_iam_binding.decrypt.members) == "serviceAccount:testapi" &&
      keys(yandex_function.preview.environment) == tolist(["ACADEMY_PREVIEW_DIGEST", "ACADEMY_PREVIEW_END", "ACADEMY_PREVIEW_START"]) &&
      yandex_function_iam_binding.preview.function_id == "gatekeeper" &&
      yandex_function_iam_binding.preview.role == "functions.functionInvoker" &&
      one(yandex_function_iam_binding.preview.members) == local.gateway &&
      yandex_function_scaling_policy.preview.function_id == "gatekeeper" &&
      one(yandex_function_scaling_policy.preview.policy).zone_instances_limit == 1 &&
      one(yandex_function_scaling_policy.preview.policy).zone_requests_limit == 2
    )
    error_message = "Only the gateway invokes a bounded authorizer without any runtime permissions or application data."
  }
  assert {
    condition = (
      jsondecode(yandex_api_gateway.test.spec)["x-yc-apigateway"].smartWebSecurity.securityProfileId == "testsecurity" &&
      yandex_sws_security_profile.stage.default_action == "DENY" &&
      yandex_sws_security_profile.stage.advanced_rate_limiter_profile_id == "testlimit" &&
      length(yandex_sws_security_profile.stage.security_rule) == 1
    )
    error_message = "The entire preview must use the dedicated default-deny profile and limit."
  }
  assert {
    condition = alltrue([for rule in yandex_sws_security_profile.stage.security_rule :
      !rule.dry_run && rule.rule_condition[0].action == "ALLOW" &&
      one(rule.rule_condition[0].condition[0].source_ip[0].ip_ranges_match[0].ip_ranges) == "192.0.2.10/32" &&
      rule.rule_condition[0].condition[0].request_uri[0].path[0].exact_not_match == "/api/result"
    ])
    error_message = "Preview access must be restricted to the single test host."
  }
  assert {
    condition = (
      contains(keys(local.api_paths), "/api/zero/status") &&
      length(setintersection(keys(local.api_paths), ["/api/zero/order", "/api/result", "/success", "/fail"])) == 0
    )
    error_message = "Preview must omit checkout, callback and browser return routes."
  }
  assert {
    condition = (
      yandex_function.api.concurrency == 1 &&
      one(yandex_function_scaling_policy.stage.policy).tag == "$latest" &&
      one(yandex_function_scaling_policy.stage.policy).zone_instances_limit == 1 &&
      one(yandex_function_scaling_policy.stage.policy).zone_requests_limit == 2
    )
    error_message = "Function limits must apply to the invoked version."
  }
}

run "limited_checkout" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  assert {
    condition = alltrue(flatten([for path, operations in jsondecode(yandex_api_gateway.test.spec).paths : [
      for method, operation in operations :
      path == "/api/result" && method == "post" ? operation.security == [] : operation.security == [{ preview = [] }]
    ]]))
    error_message = "Only the signed POST callback can bypass preview authorization during test checkout."
  }
  assert {
    condition = (
      jsondecode(yandex_api_gateway.test.spec)["x-yc-apigateway"].smartWebSecurity.securityProfileId == "testsecurity" &&
      yandex_sws_security_profile.stage.advanced_rate_limiter_profile_id == "testlimit" &&
      yandex_sws_security_profile.stage.default_action == "DENY" &&
      length(yandex_sws_security_profile.stage.security_rule) == 2 &&
      one(keys(local.api_paths["/api/result"])) == "post"
    )
    error_message = "Checkout may only add a POST notification exception to the protected gateway."
  }
  assert {
    condition = alltrue([for rule in yandex_sws_security_profile.stage.security_rule :
      !rule.dry_run && rule.rule_condition[0].action == "ALLOW" &&
      (rule.name == "preview-host" ?
        one(rule.rule_condition[0].condition[0].source_ip[0].ip_ranges_match[0].ip_ranges) == "192.0.2.10/32" :
        rule.name == "test-notification" &&
        one(rule.rule_condition[0].condition[0].http_method[0].http_methods).exact_match == "POST" &&
        rule.rule_condition[0].condition[0].request_uri[0].path[0].exact_match == "/api/result"
      )
    ])
    error_message = "All other paths require the designated source address."
  }
  assert {
    condition = alltrue([for rule in yandex_sws_advanced_rate_limiter_profile.stage.advanced_rate_limiter_rule :
      !rule.dry_run && length(rule.dynamic_quota) == 0 && length(rule.static_quota[0].condition) == 0 &&
      rule.static_quota[0].action == "DENY" && rule.static_quota[0].limit == 300 && rule.static_quota[0].period == 3600
    ])
    error_message = "Both allowed rules must share the same unconditional hourly request quota."
  }
}

run "reject_missing_host" {
  command = plan
  variables {
    stage_ipv4 = ""
  }
  expect_failures = [var.stage_ipv4]
}

run "reject_missing_preview_digest" {
  command = plan
  variables {
    preview_digest = ""
  }
  expect_failures = [var.preview_digest]
}

run "reject_shared_invitation" {
  command = plan
  variables {
    secret_version_id = "fixture"
    preview_digest    = sha256("synthetic")
  }
  expect_failures = [var.preview_digest]
}

run "sealed_after_expiry" {
  command = plan
  variables {
    seal_preview  = true
    preview_start = "2000-01-01T00:00:00Z"
    preview_end   = "2000-01-01T00:45:00Z"
  }
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "testgateway", domain = "fixture.apigw.yandexcloud.net", status = "STOPPED" }
  }
  assert {
    condition = (
      yandex_function.api.environment["ACADEMY_CHECKOUT"] == "disabled" &&
      length(yandex_function.api.secrets) == 0 && length(data.yandex_lockbox_secret.test) == 0 &&
      length(yandex_lockbox_secret_iam_binding.read) == 0 &&
      !contains(keys(local.api_paths), "/api/result") &&
      timecmp(yandex_function.preview.environment["ACADEMY_PREVIEW_END"], plantimestamp()) <= 0
    )
    error_message = "Closing the preview must not reopen an expired pass or retain payment access."
  }
}

run "reject_sealed_live_window" {
  command = plan
  variables { seal_preview = true }
  expect_failures = [yandex_function.preview]
}

run "reject_sealed_checkout" {
  command = plan
  variables {
    seal_preview      = true
    secret_version_id = "fixture"
  }
  expect_failures = [yandex_function.preview]
}

run "reject_order_outliving_preview" {
  command = plan
  variables {
    secret_version_id = "fixture"
    preview_end       = timeadd(timestamp(), "10m")
  }
  expect_failures = [yandex_function.api]
}

run "reject_expired_preview" {
  command = plan
  variables {
    preview_start = "2000-01-01T00:00:00Z"
    preview_end   = "2000-01-01T00:45:00Z"
  }
  expect_failures = [yandex_function.preview]
}

run "reject_overlong_preview" {
  command = plan
  variables {
    preview_end = timeadd(timestamp(), "46m")
  }
  expect_failures = [yandex_function.preview]
}

run "reject_non_utc_preview" {
  command = plan
  variables {
    preview_start = "2000-01-01T00:00:00+03:00"
  }
  expect_failures = [yandex_function.preview]
}

run "reject_missing_authorizer" {
  command = plan
  override_resource {
    override_during = plan
    target          = yandex_function.preview
    values          = { id = "" }
  }
  expect_failures = [yandex_function.preview]
}

run "reject_checkout_without_authorizer" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  override_resource {
    override_during = plan
    target          = yandex_function.preview
    values          = { id = "" }
  }
  expect_failures = [yandex_function.preview]
}

run "reject_network_during_checkout" {
  command = plan
  variables {
    stage_ipv4        = "0.0.0.0/0"
    secret_version_id = "fixture"
  }
  expect_failures = [var.stage_ipv4]
}

run "reject_list" {
  command = plan
  variables {
    stage_ipv4 = "192.0.2.10,192.0.2.11"
  }
  expect_failures = [var.stage_ipv4]
}

run "reject_expired_checkout" {
  command = plan
  variables {
    secret_version_id = "fixture"
    order_start       = "2000-01-01T00:00:00Z"
  }
  expect_failures = [yandex_function.api]
}

run "reject_checkout_without_invitation" {
  command = plan
  variables {
    secret_version_id = "fixture"
    order_digest      = ""
  }
  expect_failures = [yandex_function.api]
}

run "reject_missing_limiter" {
  command = plan
  override_resource {
    override_during = plan
    target          = yandex_sws_advanced_rate_limiter_profile.stage
    values          = { id = "" }
  }
  expect_failures = [yandex_sws_advanced_rate_limiter_profile.stage]
}

run "reject_missing_security_profile" {
  command = plan
  override_resource {
    override_during = plan
    target          = yandex_sws_security_profile.stage
    values          = { id = "" }
  }
  expect_failures = [yandex_sws_security_profile.stage]
}

run "reject_checkout_without_limiter" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  override_resource {
    override_during = plan
    target          = yandex_sws_advanced_rate_limiter_profile.stage
    values          = { id = "" }
  }
  expect_failures = [yandex_sws_advanced_rate_limiter_profile.stage]
}

run "reject_checkout_without_security_profile" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  override_resource {
    override_during = plan
    target          = yandex_sws_security_profile.stage
    values          = { id = "" }
  }
  expect_failures = [yandex_sws_security_profile.stage]
}

run "disabled_environment" {
  command = plan
  assert {
    condition = (
      alltrue([for v in values(yandex_function.api.environment) : length(v) > 0]) &&
      toset(keys(yandex_function.api.environment)) == toset(["ACADEMY_CHECKOUT", "ACADEMY_ORIGIN", "ACADEMY_YDB", "YDB_METADATA_CREDENTIALS"])
    )
    error_message = "Preview must omit all optional variables and use only nonempty values."
  }
}

run "checkout_environment" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  assert {
    condition = (
      yandex_function.api.environment["ACADEMY_ORDER_START"] == var.order_start &&
      yandex_function.api.environment["ACADEMY_ORDER_DIGEST"] == var.order_digest &&
      !contains(keys(yandex_function.api.environment), "ACADEMY_SENDER")
    )
    error_message = "Checkout needs the order window and digest without an unconfigured sender."
  }
}

run "key_only_recovery" {
  command = plan
  variables {
    secret_version_id = "fixture"
  }
  assert {
    condition = (
      contains(keys(local.api_paths), "/api/zero/recover") &&
      contains(keys(local.api_paths), "/api/zero/rotate") &&
      alltrue([for path in keys(local.api_paths) : !can(regex("/(mail|verify|unlink|save|load)$", path))]) &&
      length(yandex_function.api.secrets) == 3 &&
      !contains(keys(yandex_function.api.environment), "ACADEMY_MAIL_KEY")
    )
    error_message = "Allow only key recovery and the three checkout secrets."
  }
}

run "reject_missing_api_version" {
  command = plan
  override_resource {
    target          = yandex_function.api
    override_during = plan
    values          = { id = "api", version = "" }
  }
  expect_failures = [yandex_function.api]
}

run "reject_missing_preview_version" {
  command = plan
  override_resource {
    target          = yandex_function.preview
    override_during = plan
    values          = { id = "gatekeeper", version = "" }
  }
  expect_failures = [yandex_function.preview]
}

run "reject_zero_api_version" {
  command = plan
  override_resource {
    target          = yandex_function.api
    override_during = plan
    values          = { id = "api", version = "0" }
  }
  expect_failures = [yandex_function.api]
}
