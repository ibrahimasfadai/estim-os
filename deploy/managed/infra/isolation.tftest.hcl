mock_provider "google" {
  mock_data "google_project" {
    override_during = plan
    defaults        = { number = "123456789012" }
  }
  override_resource {
    target          = google_sql_database_instance.postgres
    override_during = plan
    values          = { connection_name = "example-develop:europe-north1:estim-dev" }
  }
  override_resource {
    target          = google_service_account.runtime["app"]
    override_during = plan
    values          = { email = "app@example.invalid", member = "serviceAccount:app@example.invalid" }
  }
  override_resource {
    target          = google_service_account.runtime["gateway"]
    override_during = plan
    values          = { email = "gateway@example.invalid", member = "serviceAccount:gateway@example.invalid" }
  }
  override_resource {
    target          = google_service_account.runtime["parts"]
    override_during = plan
    values          = { email = "parts@example.invalid", member = "serviceAccount:parts@example.invalid" }
  }
  override_resource {
    target          = google_service_account.runtime["reader"]
    override_during = plan
    values          = { email = "reader@example.invalid", member = "serviceAccount:reader@example.invalid" }
  }
}

variables {
  projects    = { development = "example-develop", production = "example-production" }
  environment = "development"
  firms       = ["0123456789abcdef0123", "aaaaaaaaaaaaaaaaaaaa"]
  release = {
    vm_image = "estim-reader-${sha1("host")}"
    digests  = { for name in ["app", "parts", "gateway", "consumer", "proxy"] : name => "sha256:${sha256(name)}" }
    versions = {
      database-url          = 1
      identity-api-key      = 2
      gateway-token         = 3
      page-key              = 4
      notification-token    = 5
      parts-token           = 6
      parts-database-url    = 7
      gateway-database-url  = 8
      consumer-database-url = 9
    }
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
    condition = (
      length(google_cloud_run_v2_service.service) == 0 &&
      length(google_compute_instance.reader) == 0 &&
      length(google_cloud_run_v2_service_iam_member.invoke) == 0 &&
      length(google_project_iam_member.sql) == 0 &&
      length(google_secret_manager_secret_iam_member.runtime) == 0 &&
      length(google_storage_bucket_iam_member.originals) == 0 &&
      length(google_storage_bucket_iam_member.staging) == 0
    )
    error_message = "The initial plan must leave the runtimes and their access disabled."
  }
}

run "reject_production_release" {
  command = plan
  variables { environment = "production" }
  expect_failures = [var.release]
}

run "reject_image_tag" {
  command = plan
  variables {
    release = merge(var.release, { digests = merge(var.release.digests, { consumer = "latest" }) })
  }
  expect_failures = [var.release]
}

run "reject_unpinned_secret" {
  command = plan
  variables {
    release = merge(var.release, { versions = merge(var.release.versions, { parts-token = 0 }) })
  }
  expect_failures = [var.release]
}

run "development" {
  command = plan
  assert {
    condition = (
      google_sql_database_instance.postgres.project == "example-develop" &&
      google_sql_database_instance.postgres.settings[0].availability_type == "ZONAL" &&
      !google_sql_database_instance.postgres.settings[0].ip_configuration[0].ipv4_enabled &&
      google_sql_database_instance.postgres.settings[0].connector_enforcement == "REQUIRED" &&
      google_compute_subnetwork.services.private_ip_google_access &&
      google_dns_managed_zone.run[0].visibility == "private" &&
      length(google_project_iam_member.sql) == 4 &&
      alltrue([for k, g in google_project_iam_member.sql :
        g.role == "roles/cloudsql.client" && g.member == "serviceAccount:${k}@example.invalid" &&
        g.condition[0].expression == "resource.name == 'projects/example-develop/instances/estim-dev'"
      ])
    )
    error_message = "Only local runtime principals may connect through the development SQL connector."
  }
  assert {
    condition = (
      length(google_cloud_run_v2_service.service) == 3 &&
      alltrue([for k, s in google_cloud_run_v2_service.service :
        s.project == "example-develop" && !s.invoker_iam_disabled && s.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
        s.template[0].service_account == "${k}@example.invalid" &&
        one(s.template[0].vpc_access[0].network_interfaces).subnetwork == "estim-dev-services" &&
        s.template[0].containers[0].image == "europe-north1-docker.pkg.dev/example-develop/estim/${k}@${var.release.digests[k]}" &&
        s.template[0].containers[1].image == "europe-north1-docker.pkg.dev/example-develop/estim/proxy@${var.release.digests.proxy}" &&
        contains(s.template[0].containers[1].args, "--private-ip") &&
        contains(s.template[0].containers[1].args, "example-develop:europe-north1:estim-dev") &&
        alltrue([for c in s.template[0].containers : c.volume_mounts[0].mount_path == "/cloudsql"])
      ])
    )
    error_message = "Each private service needs its own identity, pinned image and private SQL proxy."
  }
  assert {
    condition = (
      { for k, s in google_cloud_run_v2_service.service :
        k => { for e in s.template[0].containers[0].env :
          e.name => "${e.value_source[0].secret_key_ref[0].secret}/${e.value_source[0].secret_key_ref[0].version}" if length(e.value_source) > 0
        }
        } == {
        app   = { DATABASE_URL = "database-url/1", IDENTITY_API_KEY = "identity-api-key/2" }
        parts = { DATABASE_URL = "parts-database-url/7", PARTS_TOKEN = "parts-token/6" }
        gateway = {
          DATABASE_URL     = "gateway-database-url/8"
          AI_GATEWAY_TOKEN = "gateway-token/3"
          PAGE_KEY         = "page-key/4"
          GITHUB_TOKEN     = "notification-token/5"
        }
      } &&
      alltrue([for grant in google_secret_manager_secret_iam_member.runtime :
        grant.project == "example-develop" && grant.role == "roles/secretmanager.secretAccessor"
      ]) &&
      { for k in ["app", "parts", "gateway", "reader"] :
        k => toset([for g in google_secret_manager_secret_iam_member.runtime :
          g.secret_id if g.member == "serviceAccount:${k}@example.invalid"
        ])
        } == {
        app     = toset(["database-url", "identity-api-key"])
        parts   = toset(["parts-database-url", "parts-token"])
        gateway = toset(["gateway-database-url", "gateway-token", "page-key", "notification-token"])
        reader  = toset(["consumer-database-url", "parts-token", "gateway-token"])
      } && length(google_secret_manager_secret_iam_member.runtime) == 11
    )
    error_message = "Separate SQL logins, separate bearer pairs and no browser or gateway secrets on the reader."
  }
  assert {
    condition = (
      { for e in google_cloud_run_v2_service.service["gateway"].template[0].containers[0].env :
        e.name => e.value if length(e.value_source) == 0
        } == {
        GOOGLE_CLOUD_PROJECT = "example-develop"
        FILES_BUCKET         = "example-develop-staging"
        FIRESTORE_DATABASE   = "ai-gateway-dev"
        ESTIM_SERVICES       = "cloud-run"
        ESTIM_PROVIDER       = "vertex-eu"
        VERTEX_LOCATION      = "eu"
        GITHUB_REPO          = "ibrahimasfadai/estim-os"
        DAY_LIMIT_USD        = "0"
        MONTH_LIMIT_USD      = "0"
        DAY_STEP_USD         = "0"
        MANAGED_LIMIT_USD    = "0"
      } &&
      !contains(keys(google_project_service.api), "aiplatform") &&
      google_project_iam_member.limits[0].member == "serviceAccount:gateway@example.invalid" &&
      google_storage_bucket_iam_member.staging[0].member == "serviceAccount:gateway@example.invalid" &&
      google_storage_bucket_iam_member.staging[0].bucket == "example-develop-staging"
    )
    error_message = "Only the isolated gateway may stage media and use counters. All budgets stay closed."
  }
  assert {
    condition = (
      google_compute_instance.reader[0].project == "example-develop" &&
      google_compute_instance.reader[0].service_account[0].email == "reader@example.invalid" &&
      length(google_compute_instance.reader[0].network_interface[0].access_config) == 0 &&
      google_artifact_registry_repository_iam_member.pull[0].member == "serviceAccount:reader@example.invalid" &&
      alltrue([for part in [
        "PROJECT_NUMBER=123456789012", "ENVIRONMENT=development", "GOOGLE_CLOUD_PROJECT=example-develop",
        "ESTIM_SERVICES=cloud-run", "MANAGED_LIMIT_USD=0", "--private-ip --unix-socket=/cloudsql example-develop:europe-north1:estim-dev",
        "europe-north1-docker.pkg.dev/example-develop/estim/consumer@${var.release.digests.consumer}",
        "europe-north1-docker.pkg.dev/example-develop/estim/proxy@${var.release.digests.proxy}",
        "versions access 9 --secret=consumer-database-url", "versions access 6 --secret=parts-token",
        "versions access 3 --secret=gateway-token", "/run/estim/secrets:/estim/secrets:ro"
      ] : strcontains(google_compute_instance.reader[0].metadata_startup_script, part)]) &&
      toset([for g in google_cloud_run_v2_service_iam_member.invoke : g.name]) == toset(["estim-parts-dev", "ai-gateway-dev"]) &&
      alltrue([for k, g in google_cloud_run_v2_service_iam_member.invoke :
        one(google_cloud_run_v2_service.service[k].custom_audiences) == "https://${g.name}-123456789012.europe-north1.run.app" &&
        g.member == "serviceAccount:reader@example.invalid" && g.role == "roles/run.invoker" && g.project == "example-develop"
      ])
    )
    error_message = "The VM needs pinned inputs, a private socket, no public IP and invocation access only to its two peers."
  }
}

run "private_originals" {
  command = plan
  assert {
    condition = (
      length(google_storage_bucket_iam_member.originals) == 6 &&
      alltrue([for grant in google_storage_bucket_iam_member.originals :
        contains(["serviceAccount:app@example.invalid", "serviceAccount:parts@example.invalid"], grant.member) &&
        (grant.role == "roles/storage.objectViewer" ||
        (grant.member == "serviceAccount:app@example.invalid" && grant.role == "roles/storage.objectCreator")) &&
        contains([for suffix in var.firms : "example-develop-firm-${suffix}"], grant.bucket) &&
        grant.condition[0].expression == "resource.name.startsWith('projects/_/buckets/${grant.bucket}/objects/originals/')"
      ])
    )
    error_message = "Only app and broker may read originals. Only app may create them. No listing or deletion."
  }
}

run "production" {
  command = plan
  variables {
    environment = "production"
    release     = null
  }
  assert {
    condition = (
      google_sql_database_instance.postgres.project == "example-production" &&
      google_sql_database_instance.postgres.settings[0].availability_type == "REGIONAL" &&
      google_sql_database_instance.postgres.settings[0].backup_configuration[0].point_in_time_recovery_enabled &&
      google_sql_database_instance.postgres.settings[0].connector_enforcement == "REQUIRED" &&
      !google_sql_database_instance.postgres.settings[0].ip_configuration[0].ipv4_enabled &&
      google_identity_platform_config.login.client[0].permissions[0].disabled_user_signup &&
      google_identity_platform_config.login.project == "example-production" &&
      alltrue([for secret in google_secret_manager_secret.setting : secret.project == "example-production"]) &&
      length(google_compute_instance.reader) == 0 && length(google_cloud_run_v2_service.service) == 0
    )
    error_message = "Keep regional PostgreSQL, recovery logs, private access, login and secrets isolated in production."
  }
  assert {
    condition = (
      alltrue([for bucket in google_storage_bucket.files : bucket.project == "example-production" &&
      bucket.public_access_prevention == "enforced" && bucket.uniform_bucket_level_access]) &&
      google_storage_bucket.files["staging"].soft_delete_policy[0].retention_duration_seconds == 0 &&
      length(google_storage_bucket.files["firm-0123456789abcdef0123"].lifecycle_rule) == 0
    )
    error_message = "Keep the staging expiry away from firm files."
  }
}
