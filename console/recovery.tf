# A per-job receipt for an isolated restore. No destroy, startup or day-two management.
terraform {
  required_version = "1.17.0"
  backend "local" {}
}

variable "copy" {
  type = any
}

variable "worker" {
  type = list(string)
}

resource "terraform_data" "isolated_copy" {
  input = var.copy
  lifecycle {
    prevent_destroy = true
  }
  provisioner "local-exec" {
    interpreter = var.worker
    command     = "create"
  }
}
