# The wake service can start only this VM. It cannot stop one or claim a reading.
resource "google_project_iam_custom_role" "wake" {
  count       = local.enabled ? 1 : 0
  project     = local.project
  role_id     = "estimWakeReader"
  title       = "Start the development reader"
  permissions = ["compute.instances.get", "compute.instances.start"]
  depends_on  = [google_project_service.api]
}

resource "google_compute_instance_iam_member" "wake" {
  count         = local.enabled ? 1 : 0
  project       = local.project
  zone          = google_compute_instance.reader[0].zone
  instance_name = google_compute_instance.reader[0].name
  role          = google_project_iam_custom_role.wake[0].name
  member        = google_service_account.runtime["wake"].member
  # A release replaces the VM under the same name. The old instance's IAM policy disappears.
  lifecycle {
    replace_triggered_by = [google_compute_instance.reader[0].instance_id]
  }
}

# No database or VM access for the scheduler.
resource "google_service_account" "scheduler" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  account_id = "estim-scheduler"
  depends_on = [google_project_service.api]
}

resource "google_cloud_run_v2_service_iam_member" "wake" {
  count    = local.enabled ? 1 : 0
  project  = local.project
  location = local.region
  name     = google_cloud_run_v2_service.service["wake"].name
  role     = "roles/run.invoker"
  member   = google_service_account.scheduler[0].member
}

# Scheduler is unavailable in Finland. Send only an empty POST from Belgium using
# the same project's run.app address, which qualifies for internal ingress.
resource "google_cloud_scheduler_job" "wake" {
  count            = local.enabled ? 1 : 0
  project          = local.project
  region           = "europe-west1"
  name             = "estim-wake-dev"
  schedule         = "* * * * *"
  time_zone        = "Etc/UTC"
  paused           = var.release.pause_wake
  attempt_deadline = "150s"
  http_target {
    http_method = "POST"
    uri         = "${one(google_cloud_run_v2_service.service["wake"].custom_audiences)}/wake"
    oidc_token {
      service_account_email = google_service_account.scheduler[0].email
      audience              = one(google_cloud_run_v2_service.service["wake"].custom_audiences)
    }
  }
  depends_on = [google_cloud_run_v2_service_iam_member.wake, google_compute_instance_iam_member.wake]
}

# A long boot and a legitimately long reading both warrant inspection. Never stop work here.
resource "google_monitoring_alert_policy" "reader_uptime" {
  count        = local.enabled ? 1 : 0
  project      = local.project
  display_name = "Estim development reader running over one hour"
  enabled      = true
  combiner     = "OR"
  severity     = "WARNING"

  conditions {
    display_name = "Reader VM uptime above 3600 seconds"
    condition_threshold {
      filter = join(" AND ", [
        "resource.type = \"gce_instance\"",
        "resource.labels.project_id = \"${local.project}\"",
        "resource.labels.zone = \"${google_compute_instance.reader[0].zone}\"",
        "resource.labels.instance_id = \"${google_compute_instance.reader[0].instance_id}\"",
        "metric.type = \"compute.googleapis.com/instance/uptime_total\""
      ])
      comparison      = "COMPARISON_GT"
      threshold_value = 3600
      duration        = "0s"
    }
  }
  documentation {
    mime_type = "text/markdown"
    content   = "Check queue progress and active leases. If stalled, inspect estim-bootstrap and estim-consumer logs and SQL connectivity. Let active readings finish. Confirm idle shutdown."
  }
  alert_strategy {
    auto_close = "1800s"
  }
  notification_channels = var.release.uptime_channel == null ? [] : [var.release.uptime_channel]
  depends_on            = [google_project_service.api]
}
