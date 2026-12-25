variable "region" {
  type    = string
  default = "us-east-1"
}

variable "account_id" {
  type        = string
  description = "The one AWS account this may touch."
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "The account ID is 12 digits."
  }
}

variable "repo" {
  type        = string
  default     = "ChromeData/AI-Agent-Security-And-CI-CD-Pipeline"
  description = "Exact owner and name, in the same letter case GitHub shows."
  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.repo))
    error_message = "Write it as owner/name, with no wildcard."
  }
}

# Names can be given up and taken by someone else. These numbers can't.
variable "repo_id" {
  type        = string
  description = "gh api repos/OWNER/NAME --jq .id"
  validation {
    condition     = can(regex("^[1-9][0-9]+$", var.repo_id))
    error_message = "The repo ID is a number, not the repo's name."
  }
}

variable "owner_id" {
  type        = string
  default     = "175372099"
  description = "gh api users/OWNER --jq .id"
  validation {
    condition     = can(regex("^[1-9][0-9]+$", var.owner_id))
    error_message = "The owner ID is a number, not a name."
  }
}

variable "alert_email" {
  type        = string
  description = "Who hears about hand changes and spending."
  validation {
    condition     = can(regex("^[^@ ]+@[^@ ]+\\.[^@ ]+$", var.alert_email))
    error_message = "This must be an email address."
  }
}

variable "monthly_budget" {
  type    = number
  default = 10
  validation {
    condition     = var.monthly_budget > 0 && var.monthly_budget <= 50
    error_message = "Keep this lab between 1 and 50 dollars a month."
  }
}
