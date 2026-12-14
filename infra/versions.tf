terraform {
  required_version = ">= 1.10, < 2"
  required_providers {
    yandex = {
      source  = "yandex-cloud/yandex"
      version = "0.191.0"
    }
  }
  backend "s3" {}
}
