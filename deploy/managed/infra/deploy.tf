# The account .github/workflows/development.yml deploys as. It may push images, move the four services to a new
# image or back and set the reader's next image, and nothing else.
resource "google_service_account" "deploy" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  account_id = "${local.app}-deploy"
  depends_on = [google_project_service.api]
}

resource "google_cloud_run_v2_service_iam_member" "deploy" {
  for_each = google_cloud_run_v2_service.service
  project  = local.project
  location = local.region
  name     = each.value.name
  role     = "roles/run.developer"
  member   = google_service_account.deploy[0].member
}

# A new revision runs as its service's own identity, and the reader as its own.
resource "google_service_account_iam_member" "deploy" {
  for_each           = local.enabled ? toset(["app", "parts", "gateway", "wake", "reader"]) : toset([])
  service_account_id = google_service_account.runtime[each.key].name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deploy[0].member
}

resource "google_artifact_registry_repository_iam_member" "push" {
  count      = local.enabled ? 1 : 0
  project    = local.project
  location   = local.region
  repository = google_artifact_registry_repository.images.repository_id
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.deploy[0].member
}

resource "google_project_iam_custom_role" "deploy" {
  count       = local.enabled ? 1 : 0
  project     = local.project
  role_id     = "estimDeployReader"
  title       = "Set the development reader's next image"
  permissions = ["compute.instances.get", "compute.instances.setMetadata"]
  depends_on  = [google_project_service.api]
}

resource "google_compute_instance_iam_member" "deploy" {
  count         = local.enabled ? 1 : 0
  project       = local.project
  zone          = google_compute_instance.reader[0].zone
  instance_name = google_compute_instance.reader[0].name
  role          = google_project_iam_custom_role.deploy[0].name
  member        = google_service_account.deploy[0].member
  lifecycle {
    replace_triggered_by = [google_compute_instance.reader[0].instance_id]
  }
}

# The pool's provider, made outside Terraform, takes only development.yml on main, in the environment development,
# for a push.
resource "google_service_account_iam_member" "github" {
  count              = local.enabled ? 1 : 0
  service_account_id = google_service_account.deploy[0].name
  role               = "roles/iam.workloadIdentityUser"
  member = join("/", [
    "principalSet://iam.googleapis.com/projects/${data.google_project.current.number}/locations/global",
    "workloadIdentityPools/${local.app}-github/attribute.repository/${local.services.gateway.env.GITHUB_REPO}"
  ])
}
