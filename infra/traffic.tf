variable "stage_ipv4" {
  type        = string
  description = "One IPv4 address for the isolated test. Ranges, lists and host names are refused."
  nullable    = false
  sensitive   = true
  validation {
    condition = try(
      cidrnetmask("${var.stage_ipv4}/32") == "255.255.255.255" &&
      cidrhost("${var.stage_ipv4}/32", 0) == var.stage_ipv4 &&
      !contains(["0.0.0.0", "255.255.255.255"], var.stage_ipv4),
      false
    )
    error_message = "Supply one IPv4 host address without a network prefix."
  }
}

# All requests allowed by the security profile share one counter, including notifications.
resource "yandex_sws_advanced_rate_limiter_profile" "stage" {
  folder_id = data.yandex_resourcemanager_folder.stage.id
  name      = "academy-test-limit"
  advanced_rate_limiter_rule {
    name     = "all-allowed-requests"
    priority = 1
    dry_run  = false
    static_quota {
      action = "DENY"
      limit  = 300
      period = 3600
    }
  }
  lifecycle {
    postcondition {
      condition = try(
        trimspace(self.id) != "" && length(self.advanced_rate_limiter_rule) == 1 &&
        alltrue([for rule in self.advanced_rate_limiter_rule :
          !rule.dry_run && length(rule.dynamic_quota) == 0 &&
          length(rule.static_quota) == 1 && length(rule.static_quota[0].condition) == 0 &&
          rule.static_quota[0].action == "DENY" && rule.static_quota[0].period == 3600 &&
          rule.static_quota[0].limit == 300
        ]), false
      )
      error_message = "The stage requires an enforced global quota over all permitted traffic."
    }
  }
}

resource "yandex_sws_security_profile" "stage" {
  name                             = "academy-test-private"
  folder_id                        = data.yandex_resourcemanager_folder.stage.id
  default_action                   = "DENY"
  advanced_rate_limiter_profile_id = yandex_sws_advanced_rate_limiter_profile.stage.id

  security_rule {
    name     = "preview-host"
    priority = 10
    dry_run  = false
    rule_condition {
      action = "ALLOW"
      condition {
        source_ip {
          ip_ranges_match {
            ip_ranges = ["${var.stage_ipv4}/32"]
          }
        }
        request_uri {
          path {
            exact_not_match = "/api/result"
          }
        }
      }
    }
  }

  # This admits a request to the verifier. Only the function can validate a signature.
  dynamic "security_rule" {
    for_each = local.checkout ? [1] : []
    content {
      name     = "test-notification"
      priority = 20
      dry_run  = false
      rule_condition {
        action = "ALLOW"
        condition {
          http_method {
            http_methods {
              exact_match = "POST"
            }
          }
          request_uri {
            path {
              exact_match = "/api/result"
            }
          }
        }
      }
    }
  }

  lifecycle {
    postcondition {
      condition = try(
        trimspace(self.id) != "" && self.default_action == "DENY" &&
        self.advanced_rate_limiter_profile_id == yandex_sws_advanced_rate_limiter_profile.stage.id &&
        length(self.security_rule) == (local.checkout ? 2 : 1) &&
        alltrue([for rule in self.security_rule :
          !rule.dry_run && rule.rule_condition[0].action == "ALLOW" &&
          (rule.name == "preview-host" ?
            one(rule.rule_condition[0].condition[0].source_ip[0].ip_ranges_match[0].ip_ranges) == "${var.stage_ipv4}/32" &&
            rule.rule_condition[0].condition[0].request_uri[0].path[0].exact_not_match == "/api/result" :
            local.checkout && rule.name == "test-notification" &&
            one(rule.rule_condition[0].condition[0].http_method[0].http_methods).exact_match == "POST" &&
            rule.rule_condition[0].condition[0].request_uri[0].path[0].exact_match == "/api/result"
          )
        ]), false
      )
      error_message = "The gateway requires an active default-deny profile with its dedicated request limit."
    }
  }
}

# Both limits apply per availability zone. Do not reserve idle instances.
resource "yandex_function_scaling_policy" "stage" {
  function_id = yandex_function.api.id
  policy {
    tag                  = "$latest"
    zone_instances_limit = 1
    zone_requests_limit  = 2
  }
}
