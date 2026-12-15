# Metadata only. A mocked known ID represents a gateway already tracked in stage state.
mock_provider "yandex" {
  override_during = plan
  mock_data "yandex_resourcemanager_cloud" {
    defaults = { id = "democloud", name = "academy-test" }
  }
  mock_data "yandex_resourcemanager_folder" {
    defaults = { id = "demofolder", cloud_id = "democloud", name = "academy-test", status = "active" }
  }
  mock_data "yandex_api_gateway" {
    defaults = { id = "testgateway", domain = "fixture.apigw.yandexcloud.net", status = "ACTIVE" }
  }
  mock_resource "yandex_api_gateway" {
    defaults = { id = "testgateway", domain = "fixture.apigw.yandexcloud.net" }
  }
  mock_data "yandex_lockbox_secret" {
    defaults = { folder_id = "demofolder", name = "academy-robokassa-test" }
  }
}

variables {
  academy_cloud_id = "democloud"
  folder_id        = "demofolder"
  stage_ipv4       = "192.0.2.10"
  stage_gateway_id = "testgateway"
  origin           = "https://fixture.apigw.yandexcloud.net"
  order_digest     = sha256("synthetic")
  order_start      = timestamp()
  preview_digest   = sha256("synthetic preview")
  preview_start    = timestamp()
  preview_end      = timeadd(timestamp(), "40m")
}

run "initial_preview_without_gateway_or_secret" {
  command = plan
  variables {
    origin           = "https://unconfigured.invalid"
    stage_gateway_id = ""
  }
  assert {
    condition = (
      length(data.yandex_api_gateway.approved) == 0 &&
      length(terraform_data.existing_gateway) == 0 &&
      length(data.yandex_lockbox_secret.test) == 0 &&
      length(yandex_lockbox_secret_iam_binding.read) == 0 &&
      yandex_function.api.environment["ACADEMY_CHECKOUT"] == "disabled"
    )
    error_message = "Initial creation must never depend on an existing gateway or checkout credentials."
  }
}

run "bound_preview_skips_private_metadata" {
  command = plan
  variables {
    secret_id = "unusedfixture"
  }
  assert {
    condition = (
      one(data.yandex_api_gateway.approved).name == "academy-test" &&
      one(data.yandex_api_gateway.approved).folder_id == "demofolder" &&
      one(keys(terraform_data.existing_gateway)) == one(data.yandex_api_gateway.approved).id &&
      length(data.yandex_lockbox_secret.test) == 0 &&
      length(yandex_lockbox_secret_iam_binding.read) == 0 &&
      length(yandex_function.api.secrets) == 0 && !local.checkout
    )
    error_message = "An assigned preview origin must not enable checkout or read merchant metadata."
  }
}

run "reject_unknown_gateway" {
  command = plan
  variables {
    stage_gateway_id = ""
  }
  expect_failures = [var.stage_gateway_id]
}

run "reject_incorrect_id" {
  command = plan
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "unrelated", domain = "fixture.apigw.yandexcloud.net", status = "active" }
  }
  expect_failures = [data.yandex_api_gateway.approved]
}

run "reject_inactive_gateway" {
  command = plan
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "testgateway", domain = "fixture.apigw.yandexcloud.net", status = "CREATING" }
  }
  expect_failures = [data.yandex_api_gateway.approved]
}

run "reject_different_host" {
  command = plan
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "testgateway", domain = "other.apigw.yandexcloud.net", status = "active" }
  }
  expect_failures = [data.yandex_api_gateway.approved]
}

run "reject_mismatched_managed_gateway" {
  command = plan
  override_resource {
    target          = yandex_api_gateway.test
    override_during = plan
    values          = { id = "unrelated", domain = "fixture.apigw.yandexcloud.net" }
  }
  expect_failures = [yandex_api_gateway.test]
}

run "reject_checkout_on_placeholder" {
  command = plan
  variables {
    origin            = "https://unconfigured.invalid"
    stage_gateway_id  = ""
    secret_id         = "fixture"
    secret_version_id = "fixture"
  }
  expect_failures = [var.secret_version_id]
}

run "reject_checkout_for_different_gateway" {
  command = plan
  variables {
    secret_id         = "fixture"
    secret_version_id = "fixture"
  }
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "unrelated", domain = "fixture.apigw.yandexcloud.net", status = "active" }
  }
  expect_failures = [data.yandex_api_gateway.approved]
}

run "reject_checkout_for_different_domain" {
  command = plan
  variables {
    secret_id         = "fixture"
    secret_version_id = "fixture"
  }
  override_data {
    target = data.yandex_api_gateway.approved
    values = { id = "testgateway", domain = "other.apigw.yandexcloud.net", status = "active" }
  }
  expect_failures = [data.yandex_api_gateway.approved]
}
