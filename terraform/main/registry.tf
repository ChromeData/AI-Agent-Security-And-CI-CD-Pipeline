# Holds the image for the one day the lab runs on Amazon's Kubernetes. The PC cluster pulls from GHCR instead.
resource "aws_ecr_repository" "agent" {
  name                 = "contoso-ai-lab/agentdesk"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration { scan_on_push = true }
  lifecycle { prevent_destroy = true }
}

resource "aws_ecr_lifecycle_policy" "agent" {
  repository = aws_ecr_repository.agent.name
  policy = jsonencode({ rules = [{
    rulePriority = 1
    description  = "Keep the last 10 images so the bill stays small"
    selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
    action       = { type = "expire" }
  }] })
}

output "registry" { value = aws_ecr_repository.agent.repository_url }
