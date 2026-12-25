# Every rule gets one plan it must refuse and one close to it that it must allow.
package plan_test

import data.plan

one(type, after) := {"resource_changes": [{"address": "x.y", "mode": "managed", "type": type, "change": {"actions": ["create"], "after": after}}]}

gone(type, actions) := {"resource_changes": [{"address": "x.y", "mode": "managed", "type": type, "change": {"actions": actions, "after": null}}]}

refused(doc) if count(plan.deny) > 0 with input as doc

allowed(doc) if count(plan.deny) == 0 with input as doc

policy(statement) := json.marshal({"Version": "2012-10-17", "Statement": statement})

test_not_a_plan if {
	refused({})
	refused({"resource_changes": null})
	refused({"resource_changes": [], "errored": true})
	allowed({"resource_changes": []})
}

test_ingress if {
	refused(one("aws_vpc_security_group_ingress_rule", {"cidr_ipv4": "0.0.0.0/0"}))
	refused(one("aws_vpc_security_group_ingress_rule", {"cidr_ipv4": null, "cidr_ipv6": "::/0"}))
	refused(one("aws_vpc_security_group_ingress_rule", {"cidr_ipv4": "0.0.0.0/1"}))
	refused(one("aws_security_group_rule", {"type": "ingress", "cidr_blocks": ["10.0.0.0/8", "0.0.0.0/0"]}))
	refused(one("aws_security_group", {"ingress": [{"cidr_blocks": [], "ipv6_cidr_blocks": ["::/0"]}]}))
	allowed(one("aws_vpc_security_group_ingress_rule", {"cidr_ipv4": "10.0.0.0/8"}))
	allowed(one("aws_security_group_rule", {"type": "egress", "cidr_blocks": ["0.0.0.0/0"]}))
}

test_unknown_address_is_refused if {
	doc := {"resource_changes": [{"address": "x.y", "mode": "managed", "type": "aws_vpc_security_group_ingress_rule", "change": {
		"actions": ["create"],
		"after": {},
		"after_unknown": {"cidr_ipv4": true},
	}}]}
	refused(doc)
}

test_public_bucket if {
	on := {"block_public_acls": true, "block_public_policy": true, "ignore_public_acls": true, "restrict_public_buckets": true}
	allowed(one("aws_s3_bucket_public_access_block", on))
	refused(one("aws_s3_bucket_public_access_block", object.union(on, {"block_public_policy": false})))
	refused(one("aws_s3_bucket_public_access_block", object.remove(on, ["ignore_public_acls"])))
	refused(one("aws_s3_bucket_acl", {"acl": "public-read"}))
	allowed(one("aws_s3_bucket_acl", {"acl": "private"}))
	refused(one("aws_s3_bucket_policy", {"policy": policy([{"Effect": "Allow", "Principal": "*", "Action": "s3:GetObject"}])}))
	refused(one("aws_s3_bucket_policy", {"policy": policy({"Effect": "Allow", "Principal": {"AWS": ["*"]}, "Action": "s3:GetObject"})}))
	allowed(one("aws_s3_bucket_policy", {"policy": policy([{"Effect": "Deny", "Principal": "*", "Action": "s3:*"}])}))
}

test_admin if {
	refused(one("aws_iam_policy", {"policy": policy([{"Effect": "Allow", "Action": "*", "Resource": "*"}])}))
	refused(one("aws_iam_role_policy", {"policy": policy({"Effect": "Allow", "Action": ["s3:GetObject", "IAM:*"], "Resource": "*"})}))
	refused(one("aws_iam_policy", {"policy": policy([{"Effect": "Allow", "NotAction": "s3:*", "Resource": "*"}])}))
	refused(one("aws_iam_role_policy_attachment", {"policy_arn": "arn:aws:iam::aws:policy/AdministratorAccess"}))
	allowed(one("aws_iam_role_policy_attachment", {"policy_arn": "arn:aws:iam::aws:policy/ReadOnlyAccess"}))
	allowed(one("aws_iam_policy", {"policy": policy([{"Effect": "Allow", "Action": "ecr:GetAuthorizationToken", "Resource": "*"}])}))
}

gh(extra) := one("aws_iam_role", {"assume_role_policy": policy([{
	"Effect": "Allow",
	"Action": "sts:AssumeRoleWithWebIdentity",
	"Condition": object.union(
		{"StringEquals": {
			"token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
			"token.actions.githubusercontent.com:repository_id": "1",
			"token.actions.githubusercontent.com:repository_owner_id": "2",
		}},
		extra,
	),
}])})

test_github_trust if {
	release := {
		"token.actions.githubusercontent.com:ref": "refs/heads/main",
		"token.actions.githubusercontent.com:job_workflow_ref": "o/r/.github/workflows/release.yml@refs/heads/main",
	}
	allowed(gh({"StringEquals": release}))
	allowed(gh({"StringEquals": {"token.actions.githubusercontent.com:sub": ["repo:o/r:pull_request"]}}))
	refused(gh({}))
	refused(gh({"StringEquals": object.remove(release, ["token.actions.githubusercontent.com:ref"])}))
	refused(gh({"StringEquals": {"token.actions.githubusercontent.com:sub": "repo:o/r:environment:release"}}))
	refused(gh({"StringLike": {"token.actions.githubusercontent.com:sub": "repo:o/*"}}))
	refused(one("aws_iam_role", {"assume_role_policy": policy([{"Effect": "Allow", "Action": "sts:AssumeRoleWithWebIdentity"}])}))
}

test_delete if {
	refused(gone("aws_s3_bucket", ["delete"]))
	refused(gone("aws_ecr_repository", ["forget"]))
	allowed(gone("aws_sns_topic_subscription", ["delete"]))
	replaced := {"resource_changes": [{"address": "x.y", "mode": "managed", "type": "aws_ecr_repository", "change": {"actions": ["delete", "create"], "after": {}}}]}
	refused(replaced)
}
