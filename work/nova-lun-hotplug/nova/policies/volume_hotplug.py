# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

from oslo_policy import policy

from nova.policies import base


SHOW = 'os_compute_api:os-volume-hotplug:show'
SHOW_DELETED = 'os_compute_api:os-volume-hotplug:show_deleted'
PATH = '/servers/{server_id}/os-volume_hotplug_operations/{operation_id}'


ADOPT_PREVIEW = 'os_compute_api:os-volume-lun-adoptions:preview'
ADOPT_ACCEPT = 'os_compute_api:os-volume-lun-adoptions:accept'
ADOPT_SHOW = 'os_compute_api:os-volume-lun-adoptions:show'
ADOPT_PATH = '/servers/{server_id}/os-volume_lun_adoptions'


def list_rules():
    return [policy.DocumentedRuleDefault(name=name, check_str=base.ADMIN,
        description=description, scope_types=['project'],
        operations=[{'method': method, 'path': ADOPT_PATH + suffix}])
        for name, description, method, suffix in (
            (ADOPT_PREVIEW, 'Review existing LUN adoption.', 'GET',
                '/preview'),
            (ADOPT_ACCEPT, 'Accept existing LUN topology.', 'POST', ''),
            (ADOPT_SHOW, 'Read LUN adoption status.', 'GET', '/{adoption_id}')
        )] + [policy.DocumentedRuleDefault(
        name=SHOW, check_str=base.PROJECT_READER_OR_ADMIN,
        description='Read a saved LUN operation for a live owning server.',
        operations=[{'method': 'GET', 'path': PATH}], scope_types=['project']),
        policy.DocumentedRuleDefault(
            name=SHOW_DELETED, check_str=base.ADMIN,
            description='Read LUN history after server deletion, including '
                        'a read-only search of cells after mapping archive.',
            operations=[{'method': 'GET', 'path': PATH}],
            scope_types=['project'])]
