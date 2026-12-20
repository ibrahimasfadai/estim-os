mock_provider "google" {
  override_resource {
    target          = google_service_account.runtime["app"]
    override_during = plan
    values          = { member = "serviceAccount:app@example.invalid" }
  }
  override_resource {
    target          = google_service_account.runtime["gateway"]
    override_during = plan
    values          = { member = "serviceAccount:gateway@example.invalid" }
  }
  mock_data "google_project" {
    defaults = { number = "123456789012" }
  }
}

variables {
  projects    = { development = "example-develop", production = "example-production" }
  environment = "development"
  firms       = ["0123456789abcdef0123"]
  release = {
    app_digest     = "sha256:${sha256("app")}"
    gateway_digest = "sha256:${sha256("gateway")}"
    versions       = { DATABASE_URL = 1, IDENTITY_API_KEY = 2, AI_GATEWAY_TOKEN = 3, PAGE_KEY = 4, GITHUB_TOKEN = 5 }
  }
}

run "reject_shared_project" {
  command = plan
  variables {
    projects = { development = "example-production", production = "example-production" }
  }
  expect_failures = [var.projects]
}

run "no_early_release" {
  command = plan
  variables { release = null }
  assert {
    condition     = length(google_cloud_run_v2_service.service) == 0
    error_message = "The initial plan must leave the app and gateway off."
  }
}

run "development" {
  command = plan
  assert {
    condition = (
      google_sql_database_instance.postgres.project == "example-develop" &&
      google_sql_database_instance.postgres.settings[0].availability_type == "ZONAL" &&
      google_cloud_run_v2_service.service["gateway"].name == "ai-gateway-dev" &&
      { for e in google_cloud_run_v2_service.service["gateway"].template[0].containers[0].env :
        e.name => e.value if contains(["FILES_BUCKET", "FIRESTORE_DATABASE", "GOOGLE_CLOUD_PROJECT"], e.name)
        } == {
        FILES_BUCKET         = "example-develop-staging"
        FIRESTORE_DATABASE   = "ai-gateway-dev"
        GOOGLE_CLOUD_PROJECT = "example-develop"
      }
    )
    error_message = "The development gateway must use its own files and billing counters."
  }
}

run "production" {
  command = plan
  variables { environment = "production" }
  assert {
    condition = (
      { for e in google_cloud_run_v2_service.service["app"].template[0].containers[0].env :
        e.name => e.value_source[0].secret_key_ref[0].secret if length(e.value_source) > 0
      } == { DATABASE_URL = "database-url", IDENTITY_API_KEY = "identity-api-key" } &&
      google_secret_manager_secret_iam_member.consumer["database-url"].member == "serviceAccount:app@example.invalid" &&
      google_secret_manager_secret_iam_member.consumer["gateway-token"].member == "serviceAccount:gateway@example.invalid" &&
      length(google_cloud_run_v2_service.service["gateway"].template[0].volumes) == 0 &&
      google_cloud_run_v2_service.service["app"].template[0].containers[0].volume_mounts[0].mount_path == "/cloudsql"
    )
    error_message = "The app alone takes the database socket, database login and identity key."
  }
  assert {
    condition = (
      google_sql_database_instance.postgres.project == "example-production" &&
      google_sql_database_instance.postgres.settings[0].availability_type == "REGIONAL" &&
      google_sql_database_instance.postgres.settings[0].backup_configuration[0].point_in_time_recovery_enabled &&
      google_sql_database_instance.postgres.settings[0].connector_enforcement == "REQUIRED"
    )
    error_message = "Production needs regional PostgreSQL, recovery logs and connector-only access."
  }
  assert {
    condition = (
      alltrue([for bucket in google_storage_bucket.files : bucket.project == "example-production" &&
      bucket.public_access_prevention == "enforced" && bucket.uniform_bucket_level_access]) &&
      google_storage_bucket_iam_member.staging.bucket == "example-production-staging" &&
      google_storage_bucket.files["staging"].soft_delete_policy[0].retention_duration_seconds == 0 &&
      length(google_storage_bucket.files["firm-0123456789abcdef0123"].lifecycle_rule) == 0
    )
    error_message = "Keep the staging grant and expiry away from firm files."
  }
  assert {
    condition = (
      alltrue([for s in google_cloud_run_v2_service.service : s.project == "example-production" && !s.invoker_iam_disabled]) &&
      google_cloud_run_v2_service.service["app"].template[0].containers[0].image ==
      "europe-north1-docker.pkg.dev/example-production/estim/app@${var.release.app_digest}" &&
      google_identity_platform_config.login.client[0].permissions[0].disabled_user_signup &&
      google_identity_platform_config.login.project == "example-production"
    )
    error_message = "Keep sign-up closed and run only the pinned app in the production project."
  }
}

run "private_originals" {
  command = plan
  variables { firms = ["0123456789abcdef0123", "aaaaaaaaaaaaaaaaaaaa"] }
  assert {
    condition = (
      length(google_storage_bucket_iam_member.originals) == 4 &&
      alltrue([for grant in google_storage_bucket_iam_member.originals :
        grant.member == "serviceAccount:app@example.invalid" &&
        contains(["roles/storage.objectCreator", "roles/storage.objectViewer"], grant.role) &&
        contains([for suffix in var.firms : "example-develop-firm-${suffix}"], grant.bucket) &&
        grant.condition[0].expression == "resource.name.startsWith('projects/_/buckets/${grant.bucket}/objects/originals/')"
      ])
    )
    error_message = "Only the app may create or read original parts. No listing, replacing or deleting."
  }
}
