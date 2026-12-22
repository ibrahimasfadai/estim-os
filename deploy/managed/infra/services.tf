# Only a reviewed development bundle can start runtimes. No tags, secret values or live provider grants.
variable "release" {
  type = object({
    vm_image       = string
    proxy          = string
    versions       = map(number)
    public_app     = optional(bool, false)
    public_host    = optional(string)
    pause_wake     = optional(bool, false)
    uptime_channel = optional(string)
  })
  default = null
  validation {
    condition = try(var.release.uptime_channel, null) == null || can(regex(
      "^projects/${var.projects.development}/notificationChannels/[1-9][0-9]*$", var.release.uptime_channel
    ))
    error_message = "Use an existing development notification channel name or omit uptime_channel."
  }
  validation {
    condition = var.release == null ? true : try(
      var.environment == "development" &&
      can(regex("^estim-reader-[0-9a-f]{40}$", var.release.vm_image)) &&
      can(regex("^sha256:[0-9a-f]{64}$", var.release.proxy)) &&
      toset(keys(var.release.versions)) == local.secret_ids &&
      alltrue([for v in values(var.release.versions) : v >= 1 && floor(v) == v]),
      false
    )
    error_message = "Development only. Pin the VM image by build, the SQL proxy by digest and every secret by positive integer version."
  }
}

locals {
  enabled    = var.release != null && !local.production
  public_app = local.enabled ? var.release.public_app : false
  registry   = "${local.region}-docker.pkg.dev"
  # The one host the app answers: the load balancer's domain, or release.public_host, which a rollback sets to run.app.
  public_host = local.enabled ? coalesce(var.release.public_host, var.domain) : local.host
  proxy       = local.enabled ? "${local.registry}/${local.project}/${google_artifact_registry_repository.images.repository_id}/proxy@${var.release.proxy}" : null
  services = {
    app = {
      name = local.app
      env  = { PUBLIC_ORIGIN = "https://${local.public_host}" }
    }
    parts = {
      name = "estim-parts-dev"
      env  = { ESTIM_SERVICES = "cloud-run" }
    }
    wake = {
      name    = "estim-wake-dev"
      timeout = "120s"
      env     = { ENVIRONMENT = var.environment }
    }
    gateway = {
      name    = local.gateway
      timeout = "1800s"
      env = {
        ESTIM_SERVICES     = "cloud-run"
        ESTIM_PROVIDER     = "vertex-eu"
        FILES_BUCKET       = google_storage_bucket.files["staging"].name
        FIRESTORE_DATABASE = google_firestore_database.limits.name
        VERTEX_LOCATION    = "eu"
        GITHUB_REPO        = "ibrahimasfadai/estim-os"
        DAY_LIMIT_USD      = "45"
        MONTH_LIMIT_USD    = "900"
        DAY_STEP_USD       = "20"
        MANAGED_LIMIT_USD  = "900"
      }
    }
  }
}

resource "google_cloud_run_v2_service" "service" {
  for_each = { for k, s in local.services : k => s if local.enabled }
  project  = local.project
  name     = each.value.name
  location = local.region

  # A browser reaches Estim's own login without a Cloud Run identity token.
  ingress              = each.key == "app" && local.public_app ? "INGRESS_TRAFFIC_ALL" : "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = each.key == "app" && local.public_app
  custom_audiences     = each.key == "app" ? [] : ["https://${each.value.name}-${data.google_project.current.number}.${local.region}.run.app"]
  deletion_protection  = true
  template {
    service_account                  = google_service_account.runtime[each.key].email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = lookup(each.value, "timeout", "60s")
    max_instance_request_concurrency = each.key == "wake" ? 1 : 8
    scaling {
      min_instance_count = 0
      max_instance_count = each.key == "wake" ? 1 : 3
    }
    vpc_access {
      egress = "PRIVATE_RANGES_ONLY"
      network_interfaces {
        network    = google_compute_network.private.name
        subnetwork = google_compute_subnetwork.services.name
      }
    }
    containers {
      name       = each.key
      image      = data.google_artifact_registry_docker_image.newest[each.key == "wake" ? "parts" : each.key].self_link
      command    = each.key == "wake" ? ["python"] : null
      args       = each.key == "wake" ? ["-I", "/estim/api/wake.py"] : null
      depends_on = ["proxy"]
      ports {
        container_port = 8080
      }
      resources {
        limits   = { cpu = "1", memory = contains(["app", "wake"], each.key) ? "512Mi" : "2Gi" }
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
        for_each = local.settings[each.key]
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.setting[env.value].secret_id
              version = tostring(var.release.versions[env.value])
            }
          }
        }
      }
      volume_mounts {
        name       = "postgres"
        mount_path = "/cloudsql"
      }
    }
    # The built-in socket uses public IPv4. Start a private-IP Auth Proxy v2 before Python opens its pool.
    containers {
      name  = "proxy"
      image = local.proxy
      args = [
        "--private-ip", "--unix-socket=/cloudsql", "--health-check", "--http-address=0.0.0.0",
        "--http-port=9801", google_sql_database_instance.postgres.connection_name
      ]
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }
      startup_probe {
        http_get {
          path = "/startup"
          port = 9801
        }
        period_seconds    = 2
        failure_threshold = 30
      }
      volume_mounts {
        name       = "postgres"
        mount_path = "/cloudsql"
      }
    }
    volumes {
      name = "postgres"
      empty_dir {
        medium     = "MEMORY"
        size_limit = "1Mi"
      }
    }
  }
  depends_on = [
    google_secret_manager_secret_iam_member.runtime, google_project_iam_member.app,
    google_project_iam_member.sql, google_sql_database.app
  ]
  # After creation .github/workflows/development.yml moves the image, and gcloud names itself as the client.
  lifecycle {
    ignore_changes = [client, client_version, template[0].containers[0].image]
    # The app answers a host other than run.app only once the balancer's certificate for it is active. The reference
    # orders the certificate first, so a new one stops the apply before Cloud Run changes.
    precondition {
      condition = each.key != "app" || local.public_host == local.host ? true : (
        google_certificate_manager_certificate.public[0].managed[0].domains == tolist([local.public_host]) &&
        google_certificate_manager_certificate.public[0].managed[0].state == "ACTIVE"
      )
      error_message = "Set release.public_host to the run.app host until the domain's certificate is ACTIVE."
    }
  }
}

# A new service or reader starts on the newest image of its kind in the repository, which the first plan without a
# release made. Only the deploy moves it after that.
data "google_artifact_registry_docker_image" "newest" {
  for_each      = local.enabled ? toset(["app", "parts", "gateway", "consumer"]) : toset([])
  project       = local.project
  location      = local.region
  repository_id = "estim"
  image_name    = each.key
}

output "development_login_url" {
  value = local.public_app ? "${local.services.app.env.PUBLIC_ORIGIN}/logga-in" : null
  # Cloud Run's primary URI can be an alias, so the run.app host must be one of its URLs. The app's precondition
  # checks any other host. Estim accepts only the configured Host and Origin.
  precondition {
    condition = !local.public_app || local.public_host != local.host ? true : contains(
      google_cloud_run_v2_service.service["app"].urls, local.services.app.env.PUBLIC_ORIGIN
    )
    error_message = "Serve the configured run.app origin from Cloud Run before sharing the development login URL."
  }
}

resource "google_cloud_run_v2_service_iam_member" "invoke" {
  for_each = local.enabled ? toset(["parts", "gateway"]) : toset([])
  project  = local.project
  location = local.region
  name     = google_cloud_run_v2_service.service[each.key].name
  role     = "roles/run.invoker"
  member   = google_service_account.runtime["reader"].member
}
