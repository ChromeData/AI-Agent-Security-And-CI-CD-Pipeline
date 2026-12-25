terraform {
  required_version = ">= 1.11, < 2.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "6.75.0" }
  }
  # terraform init -backend-config="bucket=contoso-ai-lab-state-<account>" -backend-config="region=us-east-1"
  backend "s3" {
    key          = "main.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region              = var.region
  allowed_account_ids = [var.account_id]
  default_tags { tags = { project = "contoso-ai-lab", managed_by = "terraform" } }
}
