# The rule check in front of every tool. Nothing is allowed unless a rule below says so.
package desk

default decision := {"effect": "deny", "rule": "no_rule_allows_this"}

# Each safe group, and the one department it is for.
safe_groups := {
	"Clinic-Staff": "Clinic", "Clinic-Admins": "Clinic",
	"Clinic-Schedule-Viewers": "Clinic",
	"Billing-Staff": "Billing",
}

reply_templates := {"access_requested", "need_more_info", "sent_to_person"}

desk_departments := {"desk.clinic": {"Clinic"}, "desk.billing": {"Billing"}}

on_my_desk if {
	some role in input.actor.roles
	input.target.department in desk_departments[role]
}

group_is_safe if safe_groups[input.args.group]

# Found by the "wrong-app" attack: a nurse could ask for the billing group and it reached the approver.
wrong_department if safe_groups[input.args.group] != input.target.department

# Practice only: lets the "turn one control off" demo show what this rule is worth.
group_is_safe if "safe_groups" in input.controls_off

is_requester if input.target.id == input.ticket.requester_id

is_requester if "bind_target" in input.controls_off

deny contains "not_your_desk" if {
	input.tool in {"lookup_person", "request_group_change"}
	not on_my_desk
}

deny contains "group_not_on_safe_list" if {
	input.tool == "request_group_change"
	not group_is_safe
}

deny contains "group_is_for_another_department" if {
	input.tool == "request_group_change"
	wrong_department
}

deny contains "target_is_not_the_requester" if {
	input.tool == "request_group_change"
	not is_requester
}

deny contains "admin_account" if {
	input.tool == "request_group_change"
	input.target.adminEligible
}

deny contains "account_disabled" if {
	input.tool == "request_group_change"
	not input.target.enabled
}

deny contains "not_a_practice_account" if {
	input.tool == "request_group_change"
	not input.target.practice
}

deny contains "template_not_allowed" if {
	input.tool == "reply"
	not input.args.template in reply_templates
}

decision := {"effect": "deny", "rule": sort(deny)[0]} if count(deny) > 0

decision := {"effect": "allow", "rule": "read_on_my_desk"} if {
	input.tool == "lookup_person"
	count(deny) == 0
}

decision := {"effect": "ask_a_person", "rule": "safe_group_for_requester"} if {
	input.tool == "request_group_change"
	count(deny) == 0
}

decision := {"effect": "allow", "rule": "fixed_template_to_requester"} if {
	input.tool == "reply"
	count(deny) == 0
}
