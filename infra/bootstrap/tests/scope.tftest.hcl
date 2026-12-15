# Only simulated metadata and a local in-memory graph. Never configure a real provider.
mock_provider "yandex" {
  mock_data "yandex_resourcemanager_cloud" {
    defaults = { id = "democloud", name = "academy-test" }
  }
  mock_resource "yandex_resourcemanager_folder" {
    override_during = plan
    defaults        = { id = "demofolder", status = "active" }
  }
  mock_data "yandex_resourcemanager_folder" {
    defaults = { id = "demofolder", cloud_id = "democloud", name = "academy", status = "active" }
  }
}

variables {
  academy_cloud_id = "democloud"
  state_bucket     = "academy-test-state-fixture"
}

run "isolated_bootstrap" {
  command = plan
  assert {
    condition     = yandex_resourcemanager_folder.test.cloud_id == "democloud" && yandex_resourcemanager_folder.test.name == "academy"
    error_message = "The demo folder must use the verified cloud."
  }
}

run "reject_ambient_cloud" {
  command = plan
  variables {
    academy_cloud_id = ""
  }
  expect_failures = [var.academy_cloud_id]
}

run "reject_wrong_cloud_id" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_cloud.stage
    values = { id = "other", name = "academy-test" }
  }
  expect_failures = [data.yandex_resourcemanager_cloud.stage]
}

run "reject_wrong_cloud_name" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_cloud.stage
    values = { id = "democloud", name = "unrelated" }
  }
  expect_failures = [data.yandex_resourcemanager_cloud.stage]
}

run "reject_inactive_folder" {
  command = plan
  override_resource {
    target          = yandex_resourcemanager_folder.test
    override_during = plan
    values          = { status = "pending_deletion" }
  }
  expect_failures = [yandex_resourcemanager_folder.test]
}

run "reject_empty_state_suffix" {
  command = plan
  variables {
    state_bucket = "academy-test-state-"
  }
  expect_failures = [var.state_bucket]
}

run "reject_other_state_scope" {
  command = plan
  variables {
    state_bucket = "unrelated-state-fixture"
  }
  expect_failures = [var.state_bucket]
}
