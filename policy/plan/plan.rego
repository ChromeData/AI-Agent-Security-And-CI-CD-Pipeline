# Blocks a dangerous Terraform plan before anyone has to spot it. Input is "terraform show -json" output.
package plan

changes := [c | some c in input.resource_changes; c.mode == "managed"]

# What each resource will look like. A resource being deleted has nothing here.
after := [{"name": c.address, "type": c.type, "now": c.change.after, "unknown": object.get(c.change, "after_unknown", {})} |
	some c in changes
	is_object(c.change.after)
]

# A broken or empty file must never read as a safe plan.
deny contains "this is not a Terraform plan" if not is_plan

is_plan if is_array(input.resource_changes)

deny contains "the plan ended with an error" if input.errored

# --- Open to the internet ---
wide(cidr) if to_number(split(cidr, "/")[1]) < 8

ingress contains [r.name, cidr] if {
	some r in after
	r.type == "aws_vpc_security_group_ingress_rule"
	some key in ["cidr_ipv4", "cidr_ipv6"]
	cidr := r.now[key]
	is_string(cidr)
}

ingress contains [r.name, cidr] if {
	some r in after
	r.type == "aws_security_group_rule"
	r.now.type == "ingress"
	some key in ["cidr_blocks", "ipv6_cidr_blocks"]
	some cidr in r.now[key]
}

ingress contains [r.name, cidr] if {
	some r in after
	r.type in {"aws_security_group", "aws_default_security_group"}
	some rule in r.now.ingress
	some key in ["cidr_blocks", "ipv6_cidr_blocks"]
	some cidr in rule[key]
}

deny contains sprintf("%s: open to the internet (%s)", [name, cidr]) if {
	some [name, cidr] in ingress
	wide(cidr)
}

deny contains sprintf("%s: the plan can't say which addresses it opens to", [r.name]) if {
	some r in after
	r.type in {"aws_vpc_security_group_ingress_rule", "aws_security_group_rule"}
	object.get(r.now, "type", "ingress") == "ingress"
	some key in ["cidr_ipv4", "cidr_ipv6", "cidr_blocks", "ipv6_cidr_blocks"]
	r.unknown[key]
}

# --- Public buckets ---
deny contains sprintf("%s: %s is off", [r.name, key]) if {
	some r in after
	r.type in {"aws_s3_bucket_public_access_block", "aws_s3_account_public_access_block"}
	some key in ["block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"]
	not r.now[key]
	not r.unknown[key]
}

deny contains sprintf("%s: public access list %s", [r.name, r.now.acl]) if {
	some r in after
	r.type in {"aws_s3_bucket_acl", "aws_s3_bucket"}
	r.now.acl in {"public-read", "public-read-write", "authenticated-read"}
}

deny contains sprintf("%s: anyone may read or write this bucket", [r.name]) if {
	some r in after
	r.type == "aws_s3_bucket_policy"
	some s in statements(r.now.policy)
	s.Effect == "Allow"
	everyone(s.Principal)
}

everyone("*")

everyone(p) if "*" in as_list(p.AWS)

# --- Admin over everything ---
policy_types := {"aws_iam_policy", "aws_iam_role_policy", "aws_iam_user_policy", "aws_iam_group_policy"}

deny contains sprintf("%s: allows every action, or every action in IAM", [r.name]) if {
	some r in after
	r.type in policy_types
	some s in statements(r.now.policy)
	s.Effect == "Allow"
	some action in as_list(s.Action)
	regex.match(`^(\*|\*:\*|iam:\*)$`, lower(action))
}

deny contains sprintf("%s: NotAction with Allow gives everything not listed", [r.name]) if {
	some r in after
	r.type in policy_types
	some s in statements(r.now.policy)
	s.Effect == "Allow"
	s.NotAction
}

deny contains sprintf("%s: attaches %s", [r.name, arn]) if {
	some r in after
	some arn in array.concat(as_list(object.get(r.now, "policy_arn", [])), as_list(object.get(r.now, "managed_policy_arns", [])))
	is_string(arn)
	regex.match(`/(AdministratorAccess|IAMFullAccess|PowerUserAccess)$`, arn)
}

# --- GitHub sign-in that trusts too much ---
deny contains sprintf("%s: GitHub sign-in must name one %s exactly", [r.name, claim]) if {
	some r in after
	r.type == "aws_iam_role"
	some s in statements(r.now.assume_role_policy)
	s.Action == "sts:AssumeRoleWithWebIdentity"
	some claim in ["aud", "repository_id", "repository_owner_id"]
	not pinned(s, claim)
}

deny contains sprintf("%s: GitHub sign-in must name one branch and workflow, or pull requests only", [r.name]) if {
	some r in after
	r.type == "aws_iam_role"
	some s in statements(r.now.assume_role_policy)
	s.Action == "sts:AssumeRoleWithWebIdentity"
	not on_one_path(s)
}

pinned(s, claim) if {
	value := s.Condition.StringEquals[sprintf("token.actions.githubusercontent.com:%s", [claim])]
	is_string(value)
	value != ""
}

on_one_path(s) if {
	pinned(s, "ref")
	pinned(s, "job_workflow_ref")
}

on_one_path(s) if {
	subs := as_list(s.Condition.StringEquals["token.actions.githubusercontent.com:sub"])
	count(subs) > 0
	every sub in subs { endswith(sub, ":pull_request") }
}

# --- Deleting things that can't come back ---
protected := {
	"aws_s3_bucket", "aws_ecr_repository", "aws_cloudtrail", "aws_iam_openid_connect_provider",
	"aws_kms_key", "aws_db_instance", "aws_budgets_budget",
}

# "forget" leaves the thing running with nobody managing it, so it counts too. A replace lists "delete".
deny contains sprintf("%s: would %s something protected", [c.address, action]) if {
	some c in changes
	c.type in protected
	some action in c.change.actions
	action in {"delete", "forget"}
}

# --- A person should look ---
warn contains sprintf("%s: the policy isn't known until apply, so read it there", [r.name]) if {
	some r in after
	some key in ["policy", "assume_role_policy"]
	r.unknown[key] == true
}

# --- Helpers ---
as_list(x) := x if is_array(x)

as_list(x) := [x] if is_string(x)

statements(text) := s if {
	s := json.unmarshal(text).Statement
	is_array(s)
}

statements(text) := [s] if {
	s := json.unmarshal(text).Statement
	is_object(s)
}
