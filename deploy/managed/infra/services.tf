# The first plan has no services. Supply digests and numbered secret versions only after
# the images, login policy, schema and non-owner database login have been checked.
variable "release" {
  type = object({
    app_digest     = string
    gateway_digest = string
    versions = object({
      DATABASE_URL     = number
      IDENTITY_API_KEY = number
      AI_GATEWAY_TOKEN = number
      PAGE_KEY         = number
      GITHUB_TOKEN     = number
    })
  })
  default = null
  validation {
    condition = var.release == null ? true : (
      alltrue([for d in [var.release.app_digest, var.release.gateway_digest] : can(regex("^sha256:[0-9a-f]{64}$", d))]) &&
      alltrue([for v in values(var.release.versions) : v >= 1 && floor(v) == v])
    )
    error_message = "Pin both images by digest and every secret by version."
  }
}

locals {
  images = "${local.region}-docker.pkg.dev/${local.project}/${google_artifact_registry_repository.images.repository_id}"
  services = {
    app = {
      digest  = var.release == null ? null : var.release.app_digest
      name    = local.app
      secrets = local.app_secrets
      env     = { PUBLIC_ORIGIN = "https://${local.host}" }
    }
    gateway = {
      digest  = var.release == null ? null : var.release.gateway_digest
      name    = local.gateway
      secrets = local.gateway_secrets
      env = {
        FILES_BUCKET       = google_storage_bucket.files["staging"].name
        FIRESTORE_DATABASE = google_firestore_database.limits.name
        VERTEX_LOCATION    = "eu"
        GITHUB_REPO        = "ibrahimasfadai/estim-os"
        DAY_LIMIT_USD      = "0"
        MONTH_LIMIT_USD    = "0"
        DAY_STEP_USD       = "0"
        MANAGED_LIMIT_USD  = "0"
      }
    }
  }
}

# Keep the invoker check on. No public grants, caller credentials or model permissions.
resource "google_cloud_run_v2_service" "service" {
  for_each = var.release == null ? {} : local.services
  project  = local.project
  name     = each.value.name
  location = local.region

  invoker_iam_disabled = false
  deletion_protection  = true
  template {
    service_account                  = google_service_account.runtime[each.key].email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = each.key == "app" ? "60s" : "1800s"
    max_instance_request_concurrency = each.key == "app" ? 8 : 40
    scaling {
      max_instance_count = 3
    }
    containers {
      image = "${local.images}/${each.key}@${each.value.digest}"
      resources {
        limits   = { cpu = "1", memory = each.key == "app" ? "512Mi" : "2Gi" }
        cpu_idle = true
      }
      dynamic "env" {
        for_each = merge({ GOOGLE_CLOUD_PROJECT = local.project }, each.value.env)
        content {
          name  = env.key
          value = env.value
        }
      }
      dynamic "env" {
        for_each = each.value.secrets
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.setting[env.value].secret_id
              version = tostring(var.release.versions[env.key])
            }
          }
        }
      }
      dynamic "volume_mounts" {
        for_each = each.key == "app" ? ["/cloudsql"] : []
        content {
          name       = "postgres"
          mount_path = volume_mounts.value
        }
      }
    }
    dynamic "volumes" {
      for_each = each.key == "app" ? [google_sql_database_instance.postgres.connection_name] : []
      content {
        name = "postgres"
        cloud_sql_instance {
          instances = [volumes.value]
        }
      }
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.consumer, google_project_iam_member.app, google_sql_database.app]
}
