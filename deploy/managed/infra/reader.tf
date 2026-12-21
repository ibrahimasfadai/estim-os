resource "google_artifact_registry_repository_iam_member" "pull" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  location   = local.region
  repository = google_artifact_registry_repository.images.repository_id
  role       = "roles/artifactregistry.reader"
  member     = google_service_account.runtime["reader"].member
}

# A new reader boots once, then shuts down on confirmed idle. Leave desired_status unset.
# Provider 8.12.0 would first start a "TERMINATED" instance and then stop it, risking an active claim.
# https://github.com/hashicorp/terraform-provider-google/blob/v8.12.0/google/services/compute/resource_compute_instance.go#L1916-L1928
resource "google_compute_instance" "reader" {
  count        = local.enabled ? 1 : 0
  project      = local.project
  zone         = "${local.region}-a"
  name         = "${local.app}-consumer"
  machine_type = "n2d-standard-4"

  boot_disk {
    initialize_params {
      image = "projects/${local.project}/global/images/${var.release.vm_image}"
      type  = "pd-balanced"
      size  = 30
    }
  }
  network_interface {
    subnetwork = google_compute_subnetwork.services.id
  }
  shielded_instance_config {
    enable_secure_boot          = true
    enable_vtpm                 = true
    enable_integrity_monitoring = true
  }
  service_account {
    email  = google_service_account.runtime["reader"].email
    scopes = ["cloud-platform"]
  }
  metadata = {
    block-project-ssh-keys  = "true"
    enable-guest-attributes = "TRUE"
    enable-oslogin          = "TRUE"
    serial-port-enable      = "FALSE"
    consumer-image          = data.google_artifact_registry_docker_image.newest["consumer"].self_link
    startup-script = templatefile("${path.module}/reader.sh.tftpl", {
      project     = local.project
      number      = data.google_project.current.number
      environment = var.environment
      # The reader and its gateway must name the same running total, or every reading stops.
      managed_limit = local.services.gateway.env.MANAGED_LIMIT_USD
      registry      = local.registry
      proxy         = local.proxy
      connection    = google_sql_database_instance.postgres.connection_name
      secrets       = local.settings.reader
      versions      = var.release.versions
      unit          = file("${path.module}/../estim-consumer.service")
    })
  }
  lifecycle {
    prevent_destroy = true
    # The deploy sets the consumer's image, which the next boot reads.
    ignore_changes = [metadata["consumer-image"]]
  }
  depends_on = [
    google_artifact_registry_repository_iam_member.pull, google_cloud_run_v2_service_iam_member.invoke,
    google_dns_record_set.run, google_secret_manager_secret_iam_member.runtime,
    google_storage_bucket_iam_member.originals, google_storage_bucket_iam_member.staging, google_project_iam_member.limits
  ]
}
