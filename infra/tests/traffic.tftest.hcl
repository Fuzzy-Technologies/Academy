# The provider only supplies synthetic metadata. Evaluate all rules on simulated plans.
mock_provider "yandex" {
  override_during = plan
  mock_data "yandex_resourcemanager_cloud" {
    defaults = { id = "democloud", name = "academy-test" }
  }
  mock_data "yandex_resourcemanager_folder" {
    defaults = { id = "demofolder", cloud_id = "democloud", name = "academy-test", status = "active" }
  }
  mock_data "yandex_lockbox_secret" {
    defaults = { folder_id = "demofolder", name = "academy-robokassa-test" }
  }
  mock_resource "yandex_function" {
    defaults = { id = "testfunction" }
  }
  mock_resource "yandex_iam_service_account" {
    defaults = { id = "testidentity" }
  }
  mock_resource "yandex_sws_advanced_rate_limiter_profile" {
    defaults = { id = "testlimit" }
  }
  mock_resource "yandex_sws_security_profile" {
    defaults = { id = "testsecurity" }
  }
}

variables {
  academy_cloud_id = "democloud"
  folder_id        = "demofolder"
  secret_id        = "fixture"
  stage_ipv4       = "192.0.2.10"
  origin           = "https://fixture.apigw.yandexcloud.net"
  order_digest     = sha256("synthetic")
  order_start      = timestamp()
}

run "private_preview" {
  command = plan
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
