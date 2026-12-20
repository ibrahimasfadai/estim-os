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
  for_each = toset([
    "aiplatform", "artifactregistry", "firestore", "iam", "identitytoolkit", "run",
    "secretmanager", "sqladmin", "storage"
  ])
  project            = local.project
  service            = "${each.key}.googleapis.com"
  disable_on_destroy = false
}

resource "google_service_account" "runtime" {
  for_each   = toset(["app", "gateway", "reader"])
  project    = local.project
  account_id = "estim-${each.key}"
  depends_on = [google_project_service.api]
}

resource "google_identity_platform_config" "login" {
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
}

resource "google_project_iam_member" "app" {
  for_each = toset(["roles/firebaseauth.viewer", "roles/cloudsql.client"])
  project  = local.project
  role     = each.key
  member   = google_service_account.runtime["app"].member
}

locals {
  app_secrets     = { DATABASE_URL = "database-url", IDENTITY_API_KEY = "identity-api-key" }
  gateway_secrets = { AI_GATEWAY_TOKEN = "gateway-token", PAGE_KEY = "page-key", GITHUB_TOKEN = "notification-token" }
}

# Populate versions separately. Terraform never reads a password, token or key.
resource "google_secret_manager_secret" "setting" {
  for_each  = toset(values(merge(local.app_secrets, local.gateway_secrets)))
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

resource "google_secret_manager_secret_iam_member" "consumer" {
  for_each = merge(
    { for id in values(local.app_secrets) : id => "app" },
    { for id in values(local.gateway_secrets) : id => "gateway" }
  )
  project   = local.project
  secret_id = google_secret_manager_secret.setting[each.key].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.runtime[each.value].member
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
