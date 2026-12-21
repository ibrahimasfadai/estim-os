locals {
  development_channels = compact([try(var.release.uptime_channel, null)])
}

# Cloud Run counts only requests that reached a revision. Scheduler also sees
# delivery failures such as a denied invocation, even on the first attempt.
resource "google_monitoring_alert_policy" "wake_failure" {
  count        = local.enabled ? 1 : 0
  project      = local.project
  display_name = "Estim development wake request failed"
  enabled      = !google_cloud_scheduler_job.wake[0].paused
  combiner     = "OR"
  severity     = "ERROR"
  conditions {
    display_name = "Scheduler reported a wake error"
    condition_matched_log {
      filter = join(" AND ", [
        "resource.type = \"cloud_scheduler_job\"",
        "resource.labels.project_id = \"${local.project}\"",
        "resource.labels.location = \"${google_cloud_scheduler_job.wake[0].region}\"",
        "resource.labels.job_id = \"${google_cloud_scheduler_job.wake[0].name}\"",
        "severity >= ERROR"
      ])
    }
  }
  alert_strategy {
    auto_close           = "1800s"
    notification_prompts = ["OPENED"]
    notification_rate_limit {
      period = "300s"
    }
  }
  documentation {
    mime_type = "text/markdown"
    content   = "Check the Scheduler execution status, wake invocation permissions, SQL and VM start permissions. Verify the next scheduled POST succeeds. Do not resubmit the tender."
  }
  notification_channels = local.development_channels
  depends_on            = [google_project_service.api]
}

# Even an empty queue returns 204 every minute. Aggregate across revisions so
# replacing a revision never leaves an old series to monitor on its own.
resource "google_monitoring_alert_policy" "service_health" {
  for_each     = local.enabled ? toset(["wake", "app"]) : toset([])
  project      = local.project
  display_name = each.key == "wake" ? "Estim development wake checks stalled" : "Estim development app server error"
  enabled      = each.key == "app" || !google_cloud_scheduler_job.wake[0].paused
  combiner     = "OR"
  severity     = "ERROR"
  conditions {
    display_name = each.key == "wake" ? "No successful wake check for five minutes" : "App returned a 5xx response"
    condition_threshold {
      filter = join(" AND ", [
        "resource.type = \"cloud_run_revision\"",
        "resource.labels.project_id = \"${local.project}\"",
        "resource.labels.location = \"${local.region}\"",
        "resource.labels.service_name = \"${google_cloud_run_v2_service.service[each.key].name}\"",
        "metric.type = \"run.googleapis.com/request_count\"",
        "metric.labels.response_code_class = \"${each.key == "wake" ? "2xx" : "5xx"}\""
      ])
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_SUM"
        cross_series_reducer = "REDUCE_SUM"
      }
      comparison              = each.key == "wake" ? "COMPARISON_LT" : "COMPARISON_GT"
      threshold_value         = each.key == "wake" ? 1 : 0
      duration                = each.key == "wake" ? "300s" : "0s"
      evaluation_missing_data = each.key == "wake" ? "EVALUATION_MISSING_DATA_ACTIVE" : null
    }
  }
  alert_strategy {
    auto_close           = "1800s"
    notification_prompts = ["OPENED", "CLOSED"]
  }
  notification_channels = local.development_channels
  depends_on            = [google_project_service.api]
}
