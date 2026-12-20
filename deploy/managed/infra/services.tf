# Only a reviewed development bundle can start runtimes. No tags, secret values or live provider grants.
variable "release" {
  type = object({
    vm_image = string
    digests = object({
      app      = string
      parts    = string
      gateway  = string
      consumer = string
      proxy    = string
    })
    versions = map(number)
  })
  default = null
  validation {
    condition = var.release == null ? true : try(
      var.environment == "development" &&
      can(regex("^estim-reader-[0-9a-f]{40}$", var.release.vm_image)) &&
      alltrue([for d in values(var.release.digests) : can(regex("^sha256:[0-9a-f]{64}$", d))]) &&
      toset(keys(var.release.versions)) == local.secret_ids &&
      alltrue([for v in values(var.release.versions) : v >= 1 && floor(v) == v]),
      false
    )
    error_message = "Development only. Pin the VM image by build, all five containers by digest and every secret by positive integer version."
  }
}

locals {
  enabled  = var.release != null && !local.production
  registry = "${local.region}-docker.pkg.dev"
  images = local.enabled ? {
    for name, digest in var.release.digests :
    name => "${local.registry}/${local.project}/${google_artifact_registry_repository.images.repository_id}/${name}@${digest}"
  } : {}
  services = {
    app = {
      name = local.app
      env  = { PUBLIC_ORIGIN = "https://${local.host}" }
    }
    parts = {
      name = "estim-parts-dev"
      env  = { ESTIM_SERVICES = "cloud-run" }
    }
    gateway = {
      name = local.gateway
      env = {
        ESTIM_SERVICES     = "cloud-run"
        ESTIM_PROVIDER     = "vertex-eu"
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

resource "google_cloud_run_v2_service" "service" {
  for_each = { for k, s in local.services : k => s if local.enabled }
  project  = local.project
  name     = each.value.name
  location = local.region

  ingress              = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  invoker_iam_disabled = false
  custom_audiences     = each.key == "app" ? [] : ["https://${each.value.name}-${data.google_project.current.number}.${local.region}.run.app"]
  deletion_protection  = true
  template {
    service_account                  = google_service_account.runtime[each.key].email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = each.key == "gateway" ? "1800s" : "60s"
    max_instance_request_concurrency = 8
    scaling {
      max_instance_count = 3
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
      image      = local.images[each.key]
      depends_on = ["proxy"]
      ports {
        container_port = 8080
      }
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
      image = local.images.proxy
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
}

resource "google_cloud_run_v2_service_iam_member" "invoke" {
  for_each = local.enabled ? toset(["parts", "gateway"]) : toset([])
  project  = local.project
  location = local.region
  name     = google_cloud_run_v2_service.service[each.key].name
  role     = "roles/run.invoker"
  member   = google_service_account.runtime["reader"].member
}
