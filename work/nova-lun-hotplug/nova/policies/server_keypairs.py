from oslo_policy import policy

from nova.policies import base


POLICY_ROOT = "os_compute_api:os-server-keypairs"
CREATE = POLICY_ROOT + ":create"


server_keypairs_policies = [
    policy.DocumentedRuleDefault(
        name=CREATE,
        check_str=base.PROJECT_MEMBER_OR_ADMIN,
        description=(
            "Add an SSH public key to an existing server. "
            "The key is applied by the guest on a subsequent boot."
        ),
        operations=[
            {
                "method": "POST",
                "path": "/servers/{server_id}/os-keypairs",
            },
        ],
        scope_types=["project"],
    ),
]


def list_rules():
    return server_keypairs_policies