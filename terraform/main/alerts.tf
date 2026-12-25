# Two alerts: money, and someone changing AWS by hand.
resource "aws_budgets_budget" "monthly" {
  name         = "contoso-ai-lab"
  budget_type  = "COST"
  limit_amount = tostring(var.monthly_budget)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = { ACTUAL = 50, FORECASTED = 100 }
    content {
      comparison_operator       = "GREATER_THAN"
      threshold                 = notification.value
      threshold_type            = "PERCENTAGE"
      notification_type         = notification.key
      subscriber_sns_topic_arns = [aws_sns_topic.alerts.arn] # one confirmed address gets every alert
    }
  }
  depends_on = [aws_sns_topic_policy.alerts]
}

# EventBridge only hears about these calls while a trail is logging. One trail is free, its storage costs cents.
resource "aws_s3_bucket" "trail" {
  bucket = "contoso-ai-lab-trail-${var.account_id}"
  lifecycle { prevent_destroy = true }
}

resource "aws_s3_bucket_public_access_block" "trail" {
  bucket                  = aws_s3_bucket.trail.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "trail" {
  bucket = aws_s3_bucket.trail.id
  rule {
    id     = "keep-90-days"
    status = "Enabled"
    filter {}
    expiration { days = 90 }
  }
}

locals {
  trail_name = "contoso-ai-lab"
  trail_arn  = "arn:aws:cloudtrail:${var.region}:${var.account_id}:trail/${local.trail_name}"
}

resource "aws_s3_bucket_policy" "trail" {
  bucket = aws_s3_bucket.trail.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:GetBucketAcl"
        Resource  = "arn:aws:s3:::${aws_s3_bucket.trail.bucket}"
        Condition = { StringEquals = { "aws:SourceArn" = local.trail_arn } }
      },
      {
        Effect    = "Allow"
        Principal = { Service = "cloudtrail.amazonaws.com" }
        Action    = "s3:PutObject"
        Resource  = "arn:aws:s3:::${aws_s3_bucket.trail.bucket}/AWSLogs/${var.account_id}/*"
        Condition = { StringEquals = { "aws:SourceArn" = local.trail_arn, "s3:x-amz-acl" = "bucket-owner-full-control" } }
      },
    ]
  })
  depends_on = [aws_s3_bucket_public_access_block.trail]
}

resource "aws_cloudtrail" "main" {
  name                          = local.trail_name
  s3_bucket_name                = aws_s3_bucket.trail.id
  is_multi_region_trail         = true
  include_global_service_events = true
  enable_log_file_validation    = true
  depends_on                    = [aws_s3_bucket_policy.trail]
}

# Terraform is run by a person for now, so its changes alert too. An alert nobody can match to a change is the real one.
# This hears one region. IAM events always arrive in us-east-1, so keep the lab there.
resource "aws_cloudwatch_event_rule" "hand_change" {
  name        = "contoso-ai-lab-hand-change"
  description = "Someone changed a firewall rule, a bucket's access, a role or the audit log"
  event_pattern = jsonencode({
    source        = ["aws.ec2", "aws.s3", "aws.iam", "aws.cloudtrail"]
    "detail-type" = ["AWS API Call via CloudTrail"]
    detail = { eventName = [
      "AuthorizeSecurityGroupIngress", "AuthorizeSecurityGroupEgress", "ModifySecurityGroupRules",
      "RevokeSecurityGroupIngress", "RevokeSecurityGroupEgress", "CreateSecurityGroup", "DeleteSecurityGroup",
      "PutBucketPolicy", "DeleteBucketPolicy", "PutBucketAcl", "PutBucketPublicAccessBlock", "DeleteBucketPublicAccessBlock",
      "UpdateAssumeRolePolicy", "AttachRolePolicy", "PutRolePolicy", "AttachUserPolicy", "PutUserPolicy", "CreateAccessKey",
      "StopLogging", "DeleteTrail", "UpdateTrail", "PutEventSelectors",
    ] }
  })
}

resource "aws_sns_topic" "alerts" { name = "contoso-ai-lab-alerts" }

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_policy" "alerts" {
  arn = aws_sns_topic.alerts.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "HandChanges"
        Effect    = "Allow"
        Principal = { Service = "events.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = { ArnEquals = { "aws:SourceArn" = aws_cloudwatch_event_rule.hand_change.arn } }
      },
      {
        Sid       = "Budget"
        Effect    = "Allow"
        Principal = { Service = "budgets.amazonaws.com" }
        Action    = "sns:Publish"
        Resource  = aws_sns_topic.alerts.arn
        Condition = {
          StringEquals = { "aws:SourceAccount" = var.account_id }
          ArnLike      = { "aws:SourceArn" = "arn:aws:budgets::${var.account_id}:*" }
        }
      },
    ]
  })
}

resource "aws_cloudwatch_event_target" "email" {
  rule = aws_cloudwatch_event_rule.hand_change.name
  arn  = aws_sns_topic.alerts.arn
  input_transformer {
    input_paths = {
      who  = "$.detail.userIdentity.arn", what = "$.detail.eventName", when = "$.detail.eventTime"
      from = "$.detail.sourceIPAddress", region = "$.detail.awsRegion", id = "$.detail.eventID"
    }
    input_template = "\"<who> called <what> in <region> at <when> from <from>. If no pull request explains it, run terraform plan. CloudTrail event <id>\""
  }
}
