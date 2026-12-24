terraform {
  required_version = ">= 1.11" # write-only arguments keep passwords out of the state file
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }
  # Fill in with: terraform init -backend-config=backend.hcl
  backend "s3" {
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { application = "aitp", environment = var.environment, managed_by = "terraform", data = "synthetic" }
  }
}
