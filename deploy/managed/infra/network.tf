# New, project-local VPC. No peering with the pilot or the other environment, NAT or inbound firewall rule.
resource "google_compute_network" "private" {
  project                 = local.project
  name                    = "${local.app}-private"
  auto_create_subnetworks = false
  depends_on              = [google_project_service.api]
}

resource "google_compute_subnetwork" "services" {
  project                  = local.project
  region                   = local.region
  name                     = "${local.app}-services"
  network                  = google_compute_network.private.id
  ip_cidr_range            = "10.40.0.0/24"
  private_ip_google_access = true
}

resource "google_compute_global_address" "sql" {
  project       = local.project
  name          = "${local.app}-sql"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 20
  network       = google_compute_network.private.id
  depends_on    = [google_compute_subnetwork.services]
}

resource "google_service_networking_connection" "sql" {
  network                 = google_compute_network.private.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.sql.name]
}

# Keep the normal run.app hostname (and token audience) on the VM. Route HTTPS via Private Google Access.
resource "google_dns_managed_zone" "run" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  name       = "${local.app}-run"
  dns_name   = "run.app."
  visibility = "private"
  private_visibility_config {
    networks {
      network_url = google_compute_network.private.self_link
    }
  }
}

resource "google_dns_record_set" "run" {
  count        = local.enabled ? 1 : 0
  project      = local.project
  managed_zone = google_dns_managed_zone.run[0].name
  name         = "*.run.app."
  type         = "A"
  ttl          = 300
  rrdatas      = ["199.36.153.8", "199.36.153.9", "199.36.153.10", "199.36.153.11"]
}
