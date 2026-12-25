# Runs against a pretend AWS. Needs no account and changes nothing.
mock_provider "aws" {
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-1:111122223333:contoso-ai-lab-alerts" }
  }
}
variables {
  account_id  = "111122223333"
  repo_id     = "900000001"
  alert_email = "alerts@contoso.example"
}

# The whole condition is compared, so dropping or loosening any one line fails here.
run "only_this_repos_release_on_main_may_push" {
  command = apply
  assert {
    condition = jsondecode(aws_iam_role.release.assume_role_policy).Statement[0].Condition == {
      StringEquals = {
        "token.actions.githubusercontent.com:aud"                 = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:repository_id"       = "900000001"
        "token.actions.githubusercontent.com:repository_owner_id" = "175372099"
        "token.actions.githubusercontent.com:ref"                 = "refs/heads/main"
        "token.actions.githubusercontent.com:job_workflow_ref"    = "ChromeData/AI-Agent-Security-And-CI-CD-Pipeline/.github/workflows/release.yml@refs/heads/main"
      }
    }
    error_message = "The release role trusts something other than release.yml on main in this repo."
  }
  assert {
    condition     = length(jsondecode(aws_iam_role.release.assume_role_policy).Statement) == 1
    error_message = "A second trust statement would be a second way in."
  }
}

run "the_preview_role_writes_only_the_lock_file" {
  command = apply
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role_policy.plan.policy).Statement :
      s.Resource == "arn:aws:s3:::contoso-ai-lab-state-111122223333/main.tfstate.tflock" ||
      alltrue([for a in flatten([s.Action]) : can(regex(":(Get|List|Describe|View)", a))])
    ])
    error_message = "The preview role can write something besides the lock file."
  }
  assert {
    condition = alltrue([
      for s in jsondecode(aws_iam_role.plan.assume_role_policy).Statement :
      s.Condition.StringEquals["token.actions.githubusercontent.com:repository_id"] == "900000001" &&
      alltrue([for sub in s.Condition.StringEquals["token.actions.githubusercontent.com:sub"] : endswith(sub, ":pull_request")])
    ])
    error_message = "The preview role trusts more than this repo's pull requests."
  }
}

run "alerts_reach_a_person" {
  command = apply
  assert {
    condition     = contains(jsondecode(aws_cloudwatch_event_rule.hand_change.event_pattern).detail.eventName, "AuthorizeSecurityGroupIngress")
    error_message = "Opening a port by hand would not alert."
  }
  assert {
    condition     = aws_cloudtrail.main.enable_logging != false && aws_sns_topic_subscription.email.endpoint == "alerts@contoso.example"
    error_message = "The alert has no trail behind it or nobody to tell."
  }
  assert {
    condition     = length(aws_budgets_budget.monthly.notification) == 2
    error_message = "The budget needs a warning at half and one on the forecast."
  }
  assert {
    condition     = alltrue([for n in aws_budgets_budget.monthly.notification : n.subscriber_sns_topic_arns == toset([aws_sns_topic.alerts.arn])])
    error_message = "Budget warnings must go to the confirmed alert address."
  }
  assert {
    condition     = alltrue([for s in jsondecode(aws_sns_topic_policy.alerts.policy).Statement : length(s.Condition) > 0 && !can(s.Principal.AWS)])
    error_message = "Only this account's own rule and budget may send alerts."
  }
  assert {
    condition     = length(distinct([for s in jsondecode(aws_sns_topic_policy.alerts.policy).Statement : s.Sid])) == 2
    error_message = "AWS refuses an alert policy unless every entry has its own name."
  }
}

run "a_repo_name_is_not_an_id" {
  command = plan
  variables { repo_id = "AI-Agent-Security-And-CI-CD-Pipeline" }
  expect_failures = [var.repo_id]
}

run "a_wildcard_repo_is_refused" {
  command = plan
  variables { repo = "ChromeData/*" }
  expect_failures = [var.repo]
}

run "a_large_budget_is_refused" {
  command = plan
  variables { monthly_budget = 500 }
  expect_failures = [var.monthly_budget]
}
