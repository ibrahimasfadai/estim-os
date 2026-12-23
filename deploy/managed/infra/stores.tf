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
      ipv4_enabled    = false
      private_network = google_compute_network.private.id
      ssl_mode        = "ENCRYPTED_ONLY"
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
  depends_on = [google_service_networking_connection.sql]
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
  count  = local.enabled ? 1 : 0
  bucket = google_storage_bucket.files["staging"].name
  role   = "roles/storage.objectUser"
  member = google_service_account.runtime["gateway"].member
}

# Vertex reads the gs:// links a reading names as its own service agent.
resource "google_storage_bucket_iam_member" "vertex" {
  count  = local.enabled ? 1 : 0
  bucket = google_storage_bucket.files["staging"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:service-${data.google_project.current.number}@gcp-sa-aiplatform.iam.gserviceaccount.com"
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
  count   = local.enabled ? 1 : 0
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
  # Each image keeps its ten newest versions, so a rollback finds the one before.
  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "keep-ten"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }
  cleanup_policies {
    id     = "delete-older"
    action = "DELETE"
    condition {
      tag_state = "ANY"
    }
  }
  depends_on = [google_project_service.api]
}

# The API creates and reads parts. The broker reads them by generation. Neither can list them.
locals {
  original_access = [
    { runtime = "app", role = "objectCreator" },
    { runtime = "app", role = "objectViewer" },
    { runtime = "parts", role = "objectViewer" }
  ]
}

resource "google_storage_bucket_iam_member" "originals" {
  for_each = {
    for pair in setproduct(var.firms, local.original_access) :
    "${pair[0]}-${pair[1].runtime}-${pair[1].role}" => {
      bucket = google_storage_bucket.files["firm-${pair[0]}"].name
      access = pair[1]
    } if local.enabled
  }
  bucket = each.value.bucket
  role   = "roles/storage.${each.value.access.role}"
  member = google_service_account.runtime[each.value.access.runtime].member
  condition {
    title      = "original_parts"
    expression = "resource.name.startsWith('projects/_/buckets/${each.value.bucket}/objects/originals/')"
  }
}

# The API deletes the parts of a tender its owner deletes. No predefined role holds this right alone. With it Google
# also lets the API replace a part. The API never does, because it writes only where no object is (ifGenerationMatch=0).
resource "google_project_iam_custom_role" "delete_originals" {
  count       = local.enabled ? 1 : 0
  project     = local.project
  role_id     = "estimDeleteOriginals"
  title       = "Delete the originals of a tender"
  permissions = ["storage.objects.delete"]
  depends_on  = [google_project_service.api]
}

resource "google_storage_bucket_iam_member" "delete_originals" {
  for_each = local.enabled ? var.firms : toset([])
  bucket   = google_storage_bucket.files["firm-${each.key}"].name
  role     = google_project_iam_custom_role.delete_originals[0].name
  member   = google_service_account.runtime["app"].member
  condition {
    title      = "original_parts"
    expression = "resource.name.startsWith('projects/_/buckets/${google_storage_bucket.files["firm-${each.key}"].name}/objects/originals/')"
  }
}
