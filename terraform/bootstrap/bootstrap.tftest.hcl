# Runs against a pretend AWS. Needs no account and changes nothing.
mock_provider "aws" {}
variables { account_id = "111122223333" }

run "state_is_safe_to_lose_and_never_public" {
  command = apply
  assert {
    condition     = aws_s3_bucket_versioning.state.versioning_configuration[0].status == "Enabled"
    error_message = "Without versions a broken state file can't be put back."
  }
  assert {
    condition = alltrue([
      aws_s3_bucket_public_access_block.state.block_public_acls,
      aws_s3_bucket_public_access_block.state.block_public_policy,
      aws_s3_bucket_public_access_block.state.ignore_public_acls,
      aws_s3_bucket_public_access_block.state.restrict_public_buckets,
    ])
    error_message = "The state bucket could be made public."
  }
  assert {
    condition     = jsondecode(aws_s3_bucket_policy.state.policy).Statement[0].Condition.Bool["aws:SecureTransport"] == "false"
    error_message = "Unencrypted connections are not refused."
  }
}

run "a_wrong_account_id_is_refused" {
  command = plan
  variables { account_id = "my-account" }
  expect_failures = [var.account_id]
}
