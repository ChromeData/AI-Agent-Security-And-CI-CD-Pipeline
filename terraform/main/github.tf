# How GitHub signs in with no stored password. AWS checks every line below against the token GitHub signs.
resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

locals {
  gh           = "token.actions.githubusercontent.com"
  owner        = split("/", var.repo)[0]
  name         = split("/", var.repo)[1]
  state_bucket = "arn:aws:s3:::contoso-ai-lab-state-${var.account_id}"
  this_repo = {
    "${local.gh}:aud"                 = "sts.amazonaws.com"
    "${local.gh}:repository_id"       = var.repo_id
    "${local.gh}:repository_owner_id" = var.owner_id
  }
}

# Pushes images to ECR. Only release.yml, only on main, only in this repo.
# A fork has another repo ID. A branch that names a release environment has another ref. Both are refused here.
# Renaming the repo changes job_workflow_ref, so sign-in stops until this file is updated. That is on purpose.
resource "aws_iam_role" "release" {
  name                 = "contoso-ai-lab-release"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = { StringEquals = merge(local.this_repo, {
        "${local.gh}:ref"              = "refs/heads/main"
        "${local.gh}:job_workflow_ref" = "${var.repo}/.github/workflows/release.yml@refs/heads/main"
      }) }
    }]
  })
}

resource "aws_iam_role_policy" "release" {
  name = "push-one-registry"
  role = aws_iam_role.release.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      # AWS only accepts "*" for this one. It returns a sign-in for the registry, not access to any image.
      { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
      {
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:CompleteLayerUpload",
          "ecr:InitiateLayerUpload", "ecr:PutImage", "ecr:UploadLayerPart",
        ]
        Resource = aws_ecr_repository.agent.arn
      },
    ]
  })
}

# Previews a change on a pull request. It reads, and the only thing it can write is Terraform's lock file.
# It can also read the whole state file, so nothing secret may ever go in there.
resource "aws_iam_role" "plan" {
  name                 = "contoso-ai-lab-plan"
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRoleWithWebIdentity"
      Principal = { Federated = aws_iam_openid_connect_provider.github.arn }
      Condition = { StringEquals = merge(local.this_repo, {
        # GitHub writes this with names only, or with names and IDs in newer repos.
        "${local.gh}:sub" = [
          "repo:${var.repo}:pull_request",
          "repo:${local.owner}@${var.owner_id}/${local.name}@${var.repo_id}:pull_request",
        ]
      }) }
    }]
  })
}

resource "aws_iam_role_policy" "plan" {
  name = "read-and-lock"
  role = aws_iam_role.plan.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "ReadSettings"
        Effect = "Allow"
        Action = [
          "budgets:ListTagsForResource", "budgets:ViewBudget", "cloudtrail:DescribeTrails", "cloudtrail:GetEventSelectors",
          "cloudtrail:GetTrail", "cloudtrail:GetTrailStatus", "cloudtrail:ListTags", "ecr:DescribeRepositories",
          "ecr:GetLifecyclePolicy", "ecr:ListTagsForResource", "events:DescribeRule", "events:ListTagsForResource",
          "events:ListTargetsByRule", "iam:GetOpenIDConnectProvider", "iam:GetRole", "iam:GetRolePolicy",
          "iam:ListAttachedRolePolicies", "iam:ListRolePolicies", "sns:GetSubscriptionAttributes",
          "sns:GetTopicAttributes", "sns:ListTagsForResource",
        ]
        Resource = "*"
      },
      {
        Sid    = "ReadBucketSettings"
        Effect = "Allow"
        Action = [
          "s3:GetAccelerateConfiguration", "s3:GetBucket*", "s3:GetEncryptionConfiguration",
          "s3:GetLifecycleConfiguration", "s3:GetReplicationConfiguration", "s3:ListBucket",
        ]
        Resource = [local.state_bucket, aws_s3_bucket.trail.arn]
      },
      { Sid = "ReadState", Effect = "Allow", Action = "s3:GetObject", Resource = "${local.state_bucket}/main.tfstate" },
      {
        Sid      = "LockFileOnly"
        Effect   = "Allow"
        Action   = ["s3:DeleteObject", "s3:GetObject", "s3:PutObject"]
        Resource = "${local.state_bucket}/main.tfstate.tflock"
      },
    ]
  })
}

output "release_role" { value = aws_iam_role.release.arn }
output "plan_role" { value = aws_iam_role.plan.arn }
