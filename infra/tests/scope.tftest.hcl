# The mock provider resolves the complete graph offline. All runs stop at the simulated plan.
mock_provider "yandex" {
  mock_data "yandex_resourcemanager_cloud" {
    defaults = { id = "democloud", name = "academy-test" }
  }
  mock_data "yandex_resourcemanager_folder" {
    defaults = { id = "demofolder", cloud_id = "democloud", name = "academy", status = "active" }
  }
}

variables {
  academy_cloud_id = "democloud"
  folder_id        = "demofolder"
  secret_id        = "fixture"
  stage_ipv4       = "192.0.2.10"
  preview_digest   = sha256("synthetic preview")
  preview_start    = timestamp()
  preview_end      = timeadd(timestamp(), "40m")
}

run "isolated_stage" {
  command = plan
  assert {
    condition     = alltrue([for identity in yandex_iam_service_account.app : identity.folder_id == "demofolder"])
    error_message = "Every service account must depend on the verified folder."
  }
}

run "reject_ambient_folder" {
  command = plan
  variables {
    folder_id = ""
  }
  expect_failures = [var.folder_id]
}

run "reject_ambient_cloud" {
  command = plan
  variables {
    academy_cloud_id = ""
  }
  expect_failures = [var.academy_cloud_id]
}

run "reject_other_cloud_id" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_cloud.stage
    values = { id = "other", name = "academy-test" }
  }
  expect_failures = [data.yandex_resourcemanager_cloud.stage]
}

run "reject_non_demo_cloud" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_cloud.stage
    values = { id = "democloud", name = "unrelated" }
  }
  expect_failures = [data.yandex_resourcemanager_cloud.stage]
}

run "reject_same_folder_name_in_another_cloud" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_folder.stage
    values = { id = "demofolder", cloud_id = "other", name = "academy", status = "active" }
  }
  expect_failures = [data.yandex_resourcemanager_folder.stage]
}

run "reject_other_folder_id" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_folder.stage
    values = { id = "other", cloud_id = "democloud", name = "academy", status = "active" }
  }
  expect_failures = [data.yandex_resourcemanager_folder.stage]
}

run "reject_similar_folder_name" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_folder.stage
    values = { id = "demofolder", cloud_id = "democloud", name = "academy-copy", status = "active" }
  }
  expect_failures = [data.yandex_resourcemanager_folder.stage]
}

run "reject_legacy_folder_name" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_folder.stage
    values = { id = "demofolder", cloud_id = "democloud", name = "academy-test", status = "active" }
  }
  expect_failures = [data.yandex_resourcemanager_folder.stage]
}

run "reject_inactive_folder" {
  command = plan
  override_data {
    target = data.yandex_resourcemanager_folder.stage
    values = { id = "demofolder", cloud_id = "democloud", name = "academy", status = "pending_deletion" }
  }
  expect_failures = [data.yandex_resourcemanager_folder.stage]
}
