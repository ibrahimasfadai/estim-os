resource "google_sql_database_instance" "postgres" {
  project             = local.project
  region              = local.region
  name                = local.app
  database_version    = "POSTGRES_17"
  deletion_protection = true
  settings {
    edition                     = "ENTERPRISE"
    tier                        = local.production ? "db-custom-1-3840" : "db-g1-small"
    availability_type           = local.production ? "REGIONAL" : "ZONAL"
    disk_type                   = "PD_SSD"
    disk_size                   = local.production ? 20 : 10
    deletion_protection_enabled = true
    connector_enforcement       = "REQUIRED"
    ip_configuration {
      # Cloud Run's built-in proxy uses IPv4. No direct clients or authorized networks.
      ipv4_enabled = true
      ssl_mode     = "ENCRYPTED_ONLY"
    }
    backup_configuration {
      enabled                        = true
      location                       = local.region
      point_in_time_recovery_enabled = true
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = local.production ? 30 : 7
      }
    }
  }
  depends_on = [google_project_service.api]
  lifecycle {
    ignore_changes = [settings[0].disk_size] # preserve automatic growth
  }
}

resource "google_sql_database" "app" {
  project  = local.project
  name     = "estim"
  instance = google_sql_database_instance.postgres.name
}

resource "google_storage_bucket" "files" {
  for_each = setunion(toset(["staging", "backups"]), toset([for id in var.firms : "firm-${id}"]))
  project  = local.project
  location = local.region
  name     = "${local.project}-${each.key}"

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  soft_delete_policy {
    retention_duration_seconds = each.key == "staging" ? 0 : 604800
  }
  dynamic "lifecycle_rule" {
    for_each = each.key == "staging" ? [7] : each.key == "backups" ? [30] : []
    content {
      action {
        type = "Delete"
      }
      condition {
        age = lifecycle_rule.value
      }
    }
  }
  depends_on = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "staging" {
  bucket = google_storage_bucket.files["staging"].name
  role   = "roles/storage.objectUser"
  member = google_service_account.runtime["gateway"].member
}

resource "google_firestore_database" "limits" {
  project                 = local.project
  name                    = local.gateway
  location_id             = "eur3"
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_ENABLED"
  depends_on              = [google_project_service.api]
}

resource "google_project_iam_member" "limits" {
  project = local.project
  member  = google_service_account.runtime["gateway"].member
  role    = "roles/datastore.user"
  condition {
    title      = "gateway_counts"
    expression = "resource.name == 'projects/${local.project}/databases/${google_firestore_database.limits.name}'"
  }
}

resource "google_artifact_registry_repository" "images" {
  project       = local.project
  location      = local.region
  format        = "DOCKER"
  repository_id = "estim"
  depends_on    = [google_project_service.api]
}

# The API resolves each object through PostgreSQL. Bucket-level list operations do
# not match the prefix. Neither worker nor gateway gets direct access to originals.
resource "google_storage_bucket_iam_member" "originals" {
  for_each = {
    for pair in setproduct(var.firms, ["objectCreator", "objectViewer"]) :
    "${pair[0]}-${pair[1]}" => { bucket = google_storage_bucket.files["firm-${pair[0]}"].name, role = pair[1] }
  }
  bucket = each.value.bucket
  role   = "roles/storage.${each.value.role}"
  member = google_service_account.runtime["app"].member
  condition {
    title      = "original_parts"
    expression = "resource.name.startsWith('projects/_/buckets/${each.value.bucket}/objects/originals/')"
  }
}
