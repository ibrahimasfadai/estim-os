terraform {
  required_version = ">= 1.9"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "8.12.0"
    }
  }
}

# One root per state. The principal for each state gets access only to its own project.
variable "projects" {
  type = object({ development = string, production = string })
  validation {
    condition = (
      var.projects.development != var.projects.production &&
      alltrue([for id in values(var.projects) : can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", id))])
    )
    error_message = "Use two different Google project IDs."
  }
}

variable "environment" {
  type = string
  validation {
    condition     = contains(["development", "production"], var.environment)
    error_message = "Select development or production."
  }
}

variable "firms" {
  description = "Opaque bucket suffixes assigned to firms in this project."
  type        = set(string)
  default     = []
  validation {
    condition     = alltrue([for id in var.firms : can(regex("^[a-f0-9]{20}$", id))])
    error_message = "Use a random 20-character hex ID for each firm."
  }
}

locals {
  project    = var.projects[var.environment]
  production = var.environment == "production"
  region     = "europe-north1"
  app        = local.production ? "estim" : "estim-dev"
  gateway    = local.production ? "ai-gateway" : "ai-gateway-dev"
  host       = "${local.app}-${data.google_project.current.number}.${local.region}.run.app"
}

provider "google" {
  project = local.project
  region  = local.region
}

data "google_project" "current" {
  project_id = local.project
}

resource "google_project_service" "api" {
  for_each = toset(concat([
    "artifactregistry", "compute", "dns", "firestore", "iam", "identitytoolkit", "run",
    "secretmanager", "servicenetworking", "sqladmin", "storage"
  ], local.enabled ? ["aiplatform", "certificatemanager", "cloudscheduler", "monitoring"] : []))
  project            = local.project
  service            = "${each.key}.googleapis.com"
  disable_on_destroy = false
}

resource "google_service_account" "runtime" {
  for_each   = toset(keys(local.settings))
  project    = local.project
  account_id = "estim-${each.key}"
  depends_on = [google_project_service.api]
}

# The provider saves client.api_key even when only permissions are configured.
# For an externally initialized dev project, pass only these live, non-secret fields.
variable "verified_development_login" {
  type = object({
    project                = string
    authorized_domains     = list(string)
    email_enabled          = bool
    password_required      = bool
    disabled_user_signup   = bool
    disabled_user_deletion = bool
  })
  default = null
  validation {
    condition = var.verified_development_login == null ? true : (
      var.environment == "development" &&
      var.verified_development_login.project == local.project &&
      var.verified_development_login.authorized_domains == tolist([local.host]) &&
      var.verified_development_login.email_enabled &&
      var.verified_development_login.password_required &&
      var.verified_development_login.disabled_user_signup &&
      var.verified_development_login.disabled_user_deletion
    )
    error_message = "Verify the development project, its sole login domain, password sign-in and disabled self-service."
  }
}

resource "google_identity_platform_config" "login" {
  count              = var.verified_development_login == null ? 1 : 0
  project            = local.project
  authorized_domains = [local.host]
  sign_in {
    email {
      enabled           = true
      password_required = true
    }
  }
  client {
    permissions {
      disabled_user_signup   = true
      disabled_user_deletion = true
    }
  }
  depends_on = [google_project_service.api]
  lifecycle {
    prevent_destroy = true
  }
}

locals {
  settings = merge({
    app   = { DATABASE_URL = "database-url", IDENTITY_API_KEY = "identity-api-key" }
    parts = { DATABASE_URL = "parts-database-url", PARTS_TOKEN = "parts-token" }
    gateway = {
      DATABASE_URL     = "gateway-database-url"
      AI_GATEWAY_TOKEN = "gateway-token"
      PAGE_KEY         = "page-key"
      GITHUB_TOKEN     = "notification-token"
    }
    reader = {
      DATABASE_URL     = "consumer-database-url"
      PARTS_TOKEN      = "parts-token"
      AI_GATEWAY_TOKEN = "gateway-token"
    }
  }, local.production ? {} : { wake = { DATABASE_URL = "wake-database-url" } })
  secret_ids = toset(flatten([for settings in local.settings : values(settings)]))
}

resource "google_project_iam_member" "app" {
  count   = local.enabled ? 1 : 0
  project = local.project
  role    = "roles/firebaseauth.viewer"
  member  = google_service_account.runtime["app"].member
}

resource "google_project_iam_member" "model" {
  count   = local.enabled ? 1 : 0
  project = local.project
  role    = "roles/aiplatform.user"
  member  = google_service_account.runtime["gateway"].member
}

resource "google_project_iam_member" "sql" {
  for_each = local.enabled ? toset(keys(local.settings)) : toset([])
  project  = local.project
  role     = "roles/cloudsql.client"
  member   = google_service_account.runtime[each.key].member
  condition {
    title      = "estim_database"
    expression = "resource.name == 'projects/${local.project}/instances/${google_sql_database_instance.postgres.name}'"
  }
}

# Populate versions separately. Terraform never reads a password, token or key.
resource "google_secret_manager_secret" "setting" {
  for_each  = local.secret_ids
  project   = local.project
  secret_id = each.key
  replication {
    user_managed {
      replicas {
        location = local.region
      }
    }
  }
  depends_on = [google_project_service.api]
}

resource "google_secret_manager_secret_iam_member" "runtime" {
  for_each = local.enabled ? merge([
    for runtime, settings in local.settings : {
      for id in values(settings) : "${runtime}/${id}" => { runtime = runtime, id = id }
    }
  ]...) : {}
  project   = local.project
  secret_id = google_secret_manager_secret.setting[each.value.id].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.runtime[each.value.runtime].member
}

resource "google_project_iam_audit_config" "access" {
  for_each = toset(["storage", "secretmanager"])
  project  = local.project
  service  = google_project_service.api[each.key].service
  audit_log_config {
    log_type = "DATA_READ"
  }
  audit_log_config {
    log_type = "DATA_WRITE"
  }
}
