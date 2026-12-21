# The domain reaches the app through a global load balancer. A DNS record proves the certificate, so it is issued
# before the address record moves. The balancer stays when public_app is off, so its IP and record stay valid.
# Required, so that a plan without the domain fails instead of destroying the address.
variable "domain" {
  description = "The host name the load balancer serves, kept out of the repository."
  type        = string
}

resource "google_compute_global_address" "public" {
  count   = local.enabled ? 1 : 0
  project = local.project
  name    = local.app
}

resource "google_compute_region_network_endpoint_group" "app" {
  count                 = local.enabled ? 1 : 0
  project               = local.project
  region                = local.region
  name                  = local.app
  network_endpoint_type = "SERVERLESS"
  cloud_run {
    service = google_cloud_run_v2_service.service["app"].name
  }
}

resource "google_compute_backend_service" "app" {
  count                 = local.enabled ? 1 : 0
  project               = local.project
  name                  = local.app
  load_balancing_scheme = "EXTERNAL_MANAGED"
  backend {
    group = google_compute_region_network_endpoint_group.app[0].id
  }
}

resource "google_compute_url_map" "app" {
  count           = local.enabled ? 1 : 0
  project         = local.project
  name            = local.app
  default_service = google_compute_backend_service.app[0].id
}

resource "google_certificate_manager_dns_authorization" "public" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  name       = local.app
  domain     = var.domain
  depends_on = [google_project_service.api]
}

resource "google_certificate_manager_certificate" "public" {
  count   = local.enabled ? 1 : 0
  project = local.project
  name    = local.app
  managed {
    domains            = [var.domain]
    dns_authorizations = [google_certificate_manager_dns_authorization.public[0].id]
  }
}

resource "google_certificate_manager_certificate_map" "public" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  name       = local.app
  depends_on = [google_project_service.api]
}

resource "google_certificate_manager_certificate_map_entry" "public" {
  count        = local.enabled ? 1 : 0
  project      = local.project
  name         = local.app
  map          = google_certificate_manager_certificate_map.public[0].name
  hostname     = var.domain
  certificates = [google_certificate_manager_certificate.public[0].id]
}

resource "google_compute_target_https_proxy" "app" {
  count           = local.enabled ? 1 : 0
  project         = local.project
  name            = local.app
  url_map         = google_compute_url_map.app[0].id
  certificate_map = "//certificatemanager.googleapis.com/${google_certificate_manager_certificate_map.public[0].id}"
}

resource "google_compute_global_forwarding_rule" "https" {
  count                 = local.enabled ? 1 : 0
  project               = local.project
  name                  = "${local.app}-https"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  ip_address            = google_compute_global_address.public[0].address
  port_range            = "443"
  target                = google_compute_target_https_proxy.app[0].id
}

# The nightly probe expects plain HTTP to answer 308 to the same address over HTTPS.
resource "google_compute_url_map" "redirect" {
  count   = local.enabled ? 1 : 0
  project = local.project
  name    = "${local.app}-http"
  default_url_redirect {
    https_redirect         = true
    redirect_response_code = "PERMANENT_REDIRECT"
    strip_query            = false
  }
}

resource "google_compute_target_http_proxy" "redirect" {
  count   = local.enabled ? 1 : 0
  project = local.project
  name    = "${local.app}-http"
  url_map = google_compute_url_map.redirect[0].id
}

resource "google_compute_global_forwarding_rule" "http" {
  count                 = local.enabled ? 1 : 0
  project               = local.project
  name                  = "${local.app}-http"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  ip_address            = google_compute_global_address.public[0].address
  port_range            = "80"
  target                = google_compute_target_http_proxy.redirect[0].id
}

output "public_address" {
  description = "The IP for the domain's A record, and the CNAME record that proves its certificate."
  value = local.enabled ? {
    ip                = google_compute_global_address.public[0].address
    dns_authorization = one(google_certificate_manager_dns_authorization.public[0].dns_resource_record)
  } : null
}
