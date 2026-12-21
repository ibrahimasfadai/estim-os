mock_provider "google" {
  mock_data "google_project" {
    override_during = plan
    defaults        = { number = "123456789012" }
  }
  mock_data "google_artifact_registry_docker_image" {
    override_during = plan
    defaults        = { self_link = "europe-north1-docker.pkg.dev/example-develop/estim/newest@sha256:0000000000000000000000000000000000000000000000000000000000000001" }
  }
  override_resource {
    target          = google_sql_database_instance.postgres
    override_during = plan
    values          = { connection_name = "example-develop:europe-north1:estim-dev" }
  }
  override_resource {
    target          = google_service_account.runtime["app"]
    override_during = plan
    values = {
      email  = "app@example.invalid"
      member = "serviceAccount:app@example.invalid"
      name   = "projects/example-develop/serviceAccounts/app@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.runtime["gateway"]
    override_during = plan
    values = {
      email  = "gateway@example.invalid"
      member = "serviceAccount:gateway@example.invalid"
      name   = "projects/example-develop/serviceAccounts/gateway@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.runtime["parts"]
    override_during = plan
    values = {
      email  = "parts@example.invalid"
      member = "serviceAccount:parts@example.invalid"
      name   = "projects/example-develop/serviceAccounts/parts@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.runtime["reader"]
    override_during = plan
    values = {
      email  = "reader@example.invalid"
      member = "serviceAccount:reader@example.invalid"
      name   = "projects/example-develop/serviceAccounts/reader@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.runtime["wake"]
    override_during = plan
    values = {
      email  = "wake@example.invalid"
      member = "serviceAccount:wake@example.invalid"
      name   = "projects/example-develop/serviceAccounts/wake@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.deploy[0]
    override_during = plan
    values = {
      email  = "deploy@example.invalid"
      member = "serviceAccount:deploy@example.invalid"
      name   = "projects/example-develop/serviceAccounts/deploy@example.invalid"
    }
  }
  override_resource {
    target          = google_service_account.scheduler[0]
    override_during = plan
    values          = { email = "scheduler@example.invalid", member = "serviceAccount:scheduler@example.invalid" }
  }
  override_resource {
    target          = google_project_iam_custom_role.wake[0]
    override_during = plan
    values          = { name = "projects/example-develop/roles/estimWakeReader" }
  }
  override_resource {
    target          = google_compute_global_address.public[0]
    override_during = plan
    values          = { address = "192.0.2.10" }
  }
  override_resource {
    target          = google_certificate_manager_dns_authorization.public[0]
    override_during = plan
    values          = { id = "projects/example-develop/locations/global/dnsAuthorizations/estim-dev" }
  }
}

variables {
  projects    = { development = "example-develop", production = "example-production" }
  environment = "development"
  firms       = ["0123456789abcdef0123", "aaaaaaaaaaaaaaaaaaaa"]
  domain      = "estim.example"
  release = {
    vm_image = "estim-reader-${sha1("host")}"
    proxy    = "sha256:${sha256("proxy")}"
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
      wake-database-url     = 10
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
      output.development_login_url == null &&
      length(google_cloud_run_v2_service.service) == 0 &&
      length(google_compute_instance.reader) == 0 &&
      length(google_cloud_run_v2_service_iam_member.invoke) == 0 &&
      length(google_cloud_run_v2_service_iam_member.wake) == 0 &&
      length(google_cloud_scheduler_job.wake) == 0 &&
      length(google_service_account.scheduler) == 0 &&
      length(google_service_account.deploy) == 0 &&
      length(google_compute_instance_iam_member.wake) == 0 &&
      length(google_project_iam_custom_role.wake) == 0 &&
      !contains(keys(google_project_service.api), "cloudscheduler") &&
      !contains(keys(google_project_service.api), "monitoring") &&
      length(google_monitoring_alert_policy.reader_uptime) == 0 &&
      length(google_monitoring_alert_policy.wake_failure) == 0 &&
      length(google_monitoring_alert_policy.service_health) == 0 &&
      length(google_project_iam_member.sql) == 0 &&
      length(google_secret_manager_secret_iam_member.runtime) == 0 &&
      length(google_storage_bucket_iam_member.originals) == 0 &&
      length(google_storage_bucket_iam_member.staging) == 0 &&
      length(google_storage_bucket_iam_member.vertex) == 0 &&
      length(google_project_iam_member.model) == 0 &&
      !contains(keys(google_project_service.api), "aiplatform") &&
      output.public_address == null && length(google_compute_global_forwarding_rule.https) == 0 &&
      !contains(keys(google_project_service.api), "certificatemanager")
    )
    error_message = "The initial plan must leave the runtimes, their access, the model and the public address disabled."
  }
}

run "verified_external_login" {
  command = plan
  variables {
    release = null
    verified_development_login = {
      project                = "example-develop"
      authorized_domains     = ["estim-dev-123456789012.europe-north1.run.app"]
      email_enabled          = true
      password_required      = true
      disabled_user_signup   = true
      disabled_user_deletion = true
    }
  }
  assert {
    condition     = length(google_identity_platform_config.login) == 0 && contains(keys(google_project_service.api), "identitytoolkit")
    error_message = "Keep the provider's computed client key out of state for an externally configured development login."
  }
}

run "reject_external_signup" {
  command = plan
  variables {
    verified_development_login = {
      project                = "example-develop"
      authorized_domains     = ["estim-dev-123456789012.europe-north1.run.app"]
      email_enabled          = true
      password_required      = true
      disabled_user_signup   = false
      disabled_user_deletion = true
    }
  }
  expect_failures = [var.verified_development_login]
}

run "reject_production_release" {
  command = plan
  variables { environment = "production" }
  expect_failures = [var.release]
}

run "reject_production_browser_entry" {
  command = plan
  variables {
    environment = "production"
    release = merge(var.release, {
      public_app = true
      versions   = { for k, v in var.release.versions : k => v if k != "wake-database-url" }
    })
  }
  expect_failures = [var.release]
}

run "reject_image_tag" {
  command = plan
  variables {
    release = merge(var.release, { proxy = "latest" })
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
      length(google_project_iam_member.sql) == 5 &&
      alltrue([for k, g in google_project_iam_member.sql :
        g.role == "roles/cloudsql.client" && g.member == "serviceAccount:${k}@example.invalid" &&
        g.condition[0].expression == "resource.name == 'projects/example-develop/instances/estim-dev'"
      ])
    )
    error_message = "Only local runtime principals may connect through the development SQL connector."
  }
  assert {
    condition = (
      output.development_login_url == null && length(google_cloud_run_v2_service.service) == 4 &&
      alltrue([for k, s in google_cloud_run_v2_service.service :
        s.project == "example-develop" && !s.invoker_iam_disabled && s.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" &&
        s.template[0].service_account == "${k}@example.invalid" &&
        one(s.template[0].vpc_access[0].network_interfaces).subnetwork == "estim-dev-services" &&
        s.template[0].containers[0].image == data.google_artifact_registry_docker_image.newest[k == "wake" ? "parts" : k].self_link &&
        s.template[0].containers[1].image == "europe-north1-docker.pkg.dev/example-develop/estim/proxy@${var.release.proxy}" &&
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
        wake  = { DATABASE_URL = "wake-database-url/10" }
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
      { for k in ["app", "parts", "gateway", "reader", "wake"] :
        k => toset([for g in google_secret_manager_secret_iam_member.runtime :
          g.secret_id if g.member == "serviceAccount:${k}@example.invalid"
        ])
        } == {
        app     = toset(["database-url", "identity-api-key"])
        wake    = toset(["wake-database-url"])
        parts   = toset(["parts-database-url", "parts-token"])
        gateway = toset(["gateway-database-url", "gateway-token", "page-key", "notification-token"])
        reader  = toset(["consumer-database-url", "parts-token", "gateway-token"])
      } && length(google_secret_manager_secret_iam_member.runtime) == 12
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
        DAY_LIMIT_USD        = "45"
        MONTH_LIMIT_USD      = "900"
        DAY_STEP_USD         = "20"
        MANAGED_LIMIT_USD    = "900"
      } &&
      contains(keys(google_project_service.api), "aiplatform") &&
      google_project_iam_member.model[0].role == "roles/aiplatform.user" &&
      google_project_iam_member.model[0].member == "serviceAccount:gateway@example.invalid" &&
      google_storage_bucket_iam_member.vertex[0].bucket == "example-develop-staging" &&
      google_storage_bucket_iam_member.vertex[0].role == "roles/storage.objectViewer" &&
      google_storage_bucket_iam_member.vertex[0].member == "serviceAccount:service-123456789012@gcp-sa-aiplatform.iam.gserviceaccount.com" &&
      google_project_iam_member.limits[0].member == "serviceAccount:gateway@example.invalid" &&
      google_storage_bucket_iam_member.staging[0].member == "serviceAccount:gateway@example.invalid" &&
      google_storage_bucket_iam_member.staging[0].bucket == "example-develop-staging"
    )
    error_message = "Only the isolated gateway may call the model, stage media and use counters, within the pilot's limits."
  }
  assert {
    condition = (
      google_compute_instance.reader[0].project == "example-develop" &&
      google_compute_instance.reader[0].desired_status == null &&
      google_compute_instance.reader[0].service_account[0].email == "reader@example.invalid" &&
      length(google_compute_instance.reader[0].network_interface[0].access_config) == 0 &&
      google_artifact_registry_repository_iam_member.pull[0].member == "serviceAccount:reader@example.invalid" &&
      # The launcher also quotes the expected values in grep commands.
      alltrue([for setting in [
        "PROJECT_NUMBER=123456789012", "ENVIRONMENT=development", "GOOGLE_CLOUD_PROJECT=example-develop",
        "ESTIM_SERVICES=cloud-run", "ESTIM_ON_DEMAND=1", "MANAGED_LIMIT_USD=900"
      ] : contains(split("\n", google_compute_instance.reader[0].metadata["startup-script"]), setting)]) &&
      alltrue([for part in [
        "--private-ip --unix-socket=/cloudsql example-develop:europe-north1:estim-dev",
        "instance/attributes/consumer-image", "europe-north1-docker.pkg.dev/example-develop/estim/consumer@sha256:*",
        "europe-north1-docker.pkg.dev/example-develop/estim/proxy@${var.release.proxy}",
        "versions access 9 --secret=consumer-database-url", "versions access 6 --secret=parts-token",
        "versions access 3 --secret=gateway-token", "/run/estim/secrets:/estim/secrets:ro"
      ] : strcontains(google_compute_instance.reader[0].metadata["startup-script"], part)]) &&
      toset([for g in google_cloud_run_v2_service_iam_member.invoke : g.name]) == toset(["estim-parts-dev", "ai-gateway-dev"]) &&
      alltrue([for k, g in google_cloud_run_v2_service_iam_member.invoke :
        one(google_cloud_run_v2_service.service[k].custom_audiences) == "https://${g.name}-123456789012.europe-north1.run.app" &&
        g.member == "serviceAccount:reader@example.invalid" && g.role == "roles/run.invoker" && g.project == "example-develop"
      ])
    )
    error_message = "The VM needs pinned inputs, a private socket, no public IP and invocation access only to its two peers."
  }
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
  assert {
    condition = (
      google_service_account.deploy[0].account_id == "estim-dev-deploy" &&
      toset([for g in google_cloud_run_v2_service_iam_member.deploy : g.name]) == toset([
        "estim-dev", "estim-parts-dev", "ai-gateway-dev", "estim-wake-dev"
      ]) &&
      alltrue([for g in google_cloud_run_v2_service_iam_member.deploy : g.role == "roles/run.developer"]) &&
      toset(keys(google_service_account_iam_member.deploy)) == toset(["app", "parts", "gateway", "wake", "reader"]) &&
      alltrue([for g in google_service_account_iam_member.deploy : g.role == "roles/iam.serviceAccountUser"]) &&
      google_artifact_registry_repository_iam_member.push[0].role == "roles/artifactregistry.writer" &&
      google_project_iam_custom_role.deploy[0].permissions == toset(["compute.instances.get", "compute.instances.setMetadata"]) &&
      google_compute_instance_iam_member.deploy[0].instance_name == "estim-dev-consumer" &&
      toset(concat(
        [for g in google_cloud_run_v2_service_iam_member.deploy : g.member],
        [for g in google_service_account_iam_member.deploy : g.member],
        google_artifact_registry_repository_iam_member.push[*].member, google_compute_instance_iam_member.deploy[*].member
      )) == toset(["serviceAccount:deploy@example.invalid"]) &&
      google_service_account_iam_member.github[0].role == "roles/iam.workloadIdentityUser" &&
      google_service_account_iam_member.github[0].member == "principalSet://iam.googleapis.com/projects/123456789012/locations/global/workloadIdentityPools/estim-dev-github/attribute.repository/ibrahimasfadai/estim-os"
    )
    error_message = "The deploy may push images, move the four services and set the reader's next image, and nothing else."
  }
}

run "development_browser_entry" {
  command = plan
  variables { release = merge(var.release, { public_app = true }) }
  override_resource {
    target          = google_cloud_run_v2_service.service["app"]
    override_during = plan
    values = {
      uri  = "https://estim-dev-alias.run.app"
      urls = ["https://estim-dev-alias.run.app", "https://estim-dev-123456789012.europe-north1.run.app"]
    }
  }
  assert {
    condition = (
      length(google_cloud_run_v2_service.service) == 4 &&
      google_cloud_run_v2_service.service["app"].ingress == "INGRESS_TRAFFIC_ALL" &&
      google_cloud_run_v2_service.service["app"].invoker_iam_disabled &&
      alltrue([for k, s in google_cloud_run_v2_service.service :
        s.ingress == "INGRESS_TRAFFIC_INTERNAL_ONLY" && !s.invoker_iam_disabled if k != "app"
      ])
    )
    error_message = "Only the opted-in development app may accept browser requests without a Cloud Run identity token."
  }
  assert {
    condition = (
      output.development_login_url == "https://estim-dev-123456789012.europe-north1.run.app/logga-in" &&
      { for e in google_cloud_run_v2_service.service["app"].template[0].containers[0].env :
        e.name => e.value if length(e.value_source) == 0
        } == {
        GOOGLE_CLOUD_PROJECT = "example-develop"
        PUBLIC_ORIGIN        = "https://estim-dev-123456789012.europe-north1.run.app"
      } &&
      google_identity_platform_config.login[0].project == "example-develop" &&
      one(google_identity_platform_config.login[0].authorized_domains) == "estim-dev-123456789012.europe-north1.run.app" &&
      google_identity_platform_config.login[0].sign_in[0].email[0].enabled &&
      google_identity_platform_config.login[0].sign_in[0].email[0].password_required &&
      google_identity_platform_config.login[0].client[0].permissions[0].disabled_user_signup
    )
    error_message = "Use one HTTPS origin for Estim and manually provisioned development accounts."
  }
  assert {
    condition = (
      contains(keys(google_project_service.api), "certificatemanager") &&
      google_compute_region_network_endpoint_group.app[0].cloud_run[0].service == "estim-dev" &&
      google_compute_backend_service.app[0].load_balancing_scheme == "EXTERNAL_MANAGED" &&
      google_certificate_manager_dns_authorization.public[0].domain == "estim.example" &&
      google_certificate_manager_certificate.public[0].managed[0].domains == tolist(["estim.example"]) &&
      google_certificate_manager_certificate.public[0].managed[0].dns_authorizations == tolist([
        google_certificate_manager_dns_authorization.public[0].id
      ]) &&
      google_certificate_manager_certificate_map_entry.public[0].hostname == "estim.example" &&
      { for k, r in { https = google_compute_global_forwarding_rule.https[0], http = google_compute_global_forwarding_rule.http[0] } :
        k => [r.port_range, r.ip_address, r.load_balancing_scheme]
        } == {
        https = ["443", google_compute_global_address.public[0].address, "EXTERNAL_MANAGED"]
        http  = ["80", google_compute_global_address.public[0].address, "EXTERNAL_MANAGED"]
      } &&
      google_compute_url_map.redirect[0].default_url_redirect[0].https_redirect &&
      google_compute_url_map.redirect[0].default_url_redirect[0].redirect_response_code == "PERMANENT_REDIRECT"
    )
    error_message = "The domain must reach the app over HTTPS with a DNS-proven certificate, and plain HTTP must answer 308."
  }
  assert {
    condition = (
      alltrue([for bucket in google_storage_bucket.files :
        bucket.public_access_prevention == "enforced" && bucket.uniform_bucket_level_access
      ])
    )
    error_message = "Browser access must leave all buckets private."
  }
}

run "reject_unserved_browser_origin" {
  command = plan
  variables { release = merge(var.release, { public_app = true }) }
  override_resource {
    target          = google_cloud_run_v2_service.service["app"]
    override_during = plan
    values          = { urls = ["https://estim-dev-alias.run.app"] }
  }
  expect_failures = [output.development_login_url]
}

run "domain_origin" {
  command = plan
  variables { release = merge(var.release, { public_app = true, public_host = "estim.example" }) }
  override_resource {
    target          = google_certificate_manager_certificate.public[0]
    override_during = plan
    values          = { managed = { state = "ACTIVE" } }
  }
  assert {
    condition = (
      output.development_login_url == "https://estim.example/logga-in" &&
      [for e in google_cloud_run_v2_service.service["app"].template[0].containers[0].env :
        e.value if e.name == "PUBLIC_ORIGIN"
      ] == ["https://estim.example"]
    )
    error_message = "Once its certificate is active, the domain is the one origin Estim answers."
  }
}

run "reject_unissued_domain_origin" {
  command = plan
  variables { release = merge(var.release, { public_app = true, public_host = "estim.example" }) }
  override_resource {
    target          = google_certificate_manager_certificate.public[0]
    override_during = plan
    values          = { managed = { state = "PROVISIONING" } }
  }
  expect_failures = [output.development_login_url]
}

run "reject_uncertified_domain_origin" {
  command = plan
  variables { release = merge(var.release, { public_app = true, public_host = "other.example" }) }
  override_resource {
    target          = google_certificate_manager_certificate.public[0]
    override_during = plan
    values          = { managed = { state = "ACTIVE" } }
  }
  expect_failures = [output.development_login_url]
}

run "on_demand" {
  command = plan
  override_resource {
    target          = google_compute_instance.reader[0]
    override_during = plan
    values          = { instance_id = "1230001" }
  }
  assert {
    condition = (
      google_monitoring_alert_policy.reader_uptime[0].enabled &&
      google_monitoring_alert_policy.reader_uptime[0].project == "example-develop" &&
      length(google_monitoring_alert_policy.reader_uptime[0].notification_channels) == 0 &&
      one([for t in one(google_monitoring_alert_policy.reader_uptime[0].conditions).condition_threshold :
        t.comparison == "COMPARISON_GT" && t.threshold_value == 3600 && t.duration == "0s" &&
        toset(split(" AND ", t.filter)) == toset([
          "resource.type = \"gce_instance\"", "resource.labels.project_id = \"example-develop\"",
          "resource.labels.zone = \"europe-north1-a\"", "resource.labels.instance_id = \"1230001\"",
          "metric.type = \"compute.googleapis.com/instance/uptime_total\""
        ])
      ])
    )
    error_message = "Warn on an hour of continuous development VM uptime without notifying anyone by default."
  }
  assert {
    condition = (
      contains(keys(google_project_service.api), "cloudscheduler") &&
      contains(keys(google_project_service.api), "monitoring") &&
      google_cloud_scheduler_job.wake[0].project == "example-develop" &&
      google_cloud_scheduler_job.wake[0].region == "europe-west1" &&
      google_cloud_scheduler_job.wake[0].schedule == "* * * * *" &&
      !google_cloud_scheduler_job.wake[0].paused &&
      google_cloud_scheduler_job.wake[0].http_target[0].http_method == "POST" &&
      google_cloud_scheduler_job.wake[0].http_target[0].body == null &&
      google_cloud_scheduler_job.wake[0].http_target[0].uri == "https://estim-wake-dev-123456789012.europe-north1.run.app/wake" &&
      google_cloud_scheduler_job.wake[0].http_target[0].oidc_token[0].audience == "https://estim-wake-dev-123456789012.europe-north1.run.app" &&
      google_cloud_scheduler_job.wake[0].http_target[0].oidc_token[0].service_account_email == "scheduler@example.invalid" &&
      google_cloud_run_v2_service_iam_member.wake[0].member == "serviceAccount:scheduler@example.invalid" &&
      google_cloud_run_v2_service_iam_member.wake[0].name == "estim-wake-dev" &&
      google_cloud_run_v2_service_iam_member.wake[0].role == "roles/run.invoker"
    )
    error_message = "Only the scheduler may post an empty, authenticated wake request every minute."
  }
  assert {
    condition = one([for t in google_cloud_run_v2_service.service["wake"].template :
      one(t.scaling).min_instance_count == 0 && one(t.scaling).max_instance_count == 1 &&
      t.containers[0].resources[0].limits.memory == "512Mi" &&
      concat(t.containers[0].command, t.containers[0].args) == tolist(["python", "-I", "/estim/api/wake.py"]) &&
      { for e in t.containers[0].env : e.name => e.value if length(e.value_source) == 0
      } == { ENVIRONMENT = "development", GOOGLE_CLOUD_PROJECT = "example-develop" }
    ])
    error_message = "The wake service must scale to zero and start only the private queue check."
  }
  assert {
    condition = (
      google_project_iam_custom_role.wake[0].permissions == toset(["compute.instances.get", "compute.instances.start"]) &&
      google_compute_instance_iam_member.wake[0].role == "projects/example-develop/roles/estimWakeReader" &&
      google_compute_instance_iam_member.wake[0].member == "serviceAccount:wake@example.invalid" &&
      google_compute_instance_iam_member.wake[0].project == "example-develop" &&
      google_compute_instance_iam_member.wake[0].instance_name == "estim-dev-consumer" &&
      google_compute_instance_iam_member.wake[0].zone == "europe-north1-a"
    )
    error_message = "The wake service may inspect and start only the development reader."
  }
  assert {
    condition = (
      toset(keys(google_monitoring_alert_policy.service_health)) == toset(["app", "wake"]) &&
      alltrue([for alert in concat(values(google_monitoring_alert_policy.service_health), google_monitoring_alert_policy.wake_failure) :
        alert.project == "example-develop" && alert.enabled && length(alert.notification_channels) == 0
      ]) &&
      toset(split(" AND ", one(one(google_monitoring_alert_policy.wake_failure).conditions).condition_matched_log[0].filter)) == toset([
        "resource.type = \"cloud_scheduler_job\"", "resource.labels.project_id = \"example-develop\"",
        "resource.labels.location = \"europe-west1\"", "resource.labels.job_id = \"estim-wake-dev\"", "severity >= ERROR"
      ]) &&
      one(google_monitoring_alert_policy.wake_failure).alert_strategy[0].notification_rate_limit[0].period == "300s"
    )
    error_message = "Catch failed deliveries for this scheduler job even before Cloud Run sees a request."
  }
  assert {
    condition = alltrue([for k, alert in google_monitoring_alert_policy.service_health :
      toset(one(alert.alert_strategy).notification_prompts) == toset(["OPENED", "CLOSED"]) &&
      one([for t in one(alert.conditions).condition_threshold :
        toset(split(" AND ", t.filter)) == toset([
          "resource.type = \"cloud_run_revision\"", "resource.labels.project_id = \"example-develop\"",
          "resource.labels.location = \"europe-north1\"",
          "resource.labels.service_name = \"${k == "wake" ? "estim-wake-dev" : "estim-dev"}\"",
          "metric.type = \"run.googleapis.com/request_count\"",
          "metric.labels.response_code_class = \"${k == "wake" ? "2xx" : "5xx"}\""
        ]) &&
        one(t.aggregations).alignment_period == "60s" && one(t.aggregations).per_series_aligner == "ALIGN_SUM" &&
        one(t.aggregations).cross_series_reducer == "REDUCE_SUM" && length(coalesce(one(t.aggregations).group_by_fields, [])) == 0 &&
        (k == "wake" ?
          t.comparison == "COMPARISON_LT" && t.threshold_value == 1 && t.duration == "300s" &&
          t.evaluation_missing_data == "EVALUATION_MISSING_DATA_ACTIVE" :
          t.comparison == "COMPARISON_GT" && t.threshold_value == 0 && t.duration == "0s" && t.evaluation_missing_data == null
        )
      ])
    ])
    error_message = "Count successful polls across revisions even when the VM sleeps. Only real app 5xx responses should trigger an app alert."
  }
}

run "reader_replaced" {
  command = plan
  variables { release = merge(var.release, { uptime_channel = "projects/example-develop/notificationChannels/789" }) }
  override_resource {
    target          = google_compute_instance.reader[0]
    override_during = plan
    values          = { instance_id = "1230002" }
  }
  assert {
    condition = (
      one(google_monitoring_alert_policy.reader_uptime[0].notification_channels) == var.release.uptime_channel &&
      alltrue([for alert in concat(values(google_monitoring_alert_policy.service_health), google_monitoring_alert_policy.wake_failure) :
        one(alert.notification_channels) == var.release.uptime_channel
      ]) &&
      strcontains(google_monitoring_alert_policy.reader_uptime[0].conditions[0].condition_threshold[0].filter,
      "resource.labels.instance_id = \"1230002\"")
    )
    error_message = "The alert must track the replacement VM and use only the selected development channel."
  }
}

run "reject_foreign_uptime_channel" {
  command = plan
  variables { release = merge(var.release, { uptime_channel = "projects/example-production/notificationChannels/789" }) }
  expect_failures = [var.release]
}

run "pause_wake" {
  command = plan
  variables { release = merge(var.release, { pause_wake = true }) }
  assert {
    condition = (
      google_cloud_scheduler_job.wake[0].paused &&
      !one(google_monitoring_alert_policy.wake_failure).enabled &&
      !google_monitoring_alert_policy.service_health["wake"].enabled &&
      google_monitoring_alert_policy.service_health["app"].enabled &&
      google_compute_instance.reader[0].desired_status == null
    )
    error_message = "Pausing wake checks for maintenance must leave an active worker alone."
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
      output.development_login_url == null &&
      google_sql_database_instance.postgres.project == "example-production" &&
      google_sql_database_instance.postgres.settings[0].availability_type == "REGIONAL" &&
      google_sql_database_instance.postgres.settings[0].backup_configuration[0].point_in_time_recovery_enabled &&
      google_sql_database_instance.postgres.settings[0].connector_enforcement == "REQUIRED" &&
      !google_sql_database_instance.postgres.settings[0].ip_configuration[0].ipv4_enabled &&
      google_identity_platform_config.login[0].client[0].permissions[0].disabled_user_signup &&
      google_identity_platform_config.login[0].project == "example-production" &&
      alltrue([for secret in google_secret_manager_secret.setting : secret.project == "example-production"]) &&
      length(google_compute_instance.reader) == 0 && length(google_cloud_run_v2_service.service) == 0 &&
      length(google_cloud_scheduler_job.wake) == 0 && length(google_service_account.scheduler) == 0 &&
      length(google_compute_global_address.public) == 0 && length(google_certificate_manager_certificate.public) == 0 &&
      !contains(keys(google_project_service.api), "cloudscheduler") &&
      !contains(keys(google_project_service.api), "monitoring") &&
      !contains(keys(google_project_service.api), "aiplatform") &&
      length(google_monitoring_alert_policy.reader_uptime) == 0 &&
      length(google_monitoring_alert_policy.wake_failure) == 0 &&
      length(google_monitoring_alert_policy.service_health) == 0 &&
      !contains(keys(google_service_account.runtime), "wake")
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
