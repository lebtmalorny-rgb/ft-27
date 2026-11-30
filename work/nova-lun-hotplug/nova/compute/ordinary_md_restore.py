# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
"""Immutable ordinary existing-MD setup and exact own-result realization."""
import copy
import re

from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_md as md
from nova.compute import ordinary_md_alias as alias_contract
from nova.privsep import ordinary_md_profile


def validate(record, request):
    common.exact(request, ('version', 'operation_id', 'host', 'bdm_uuid',
        'binding', 'name', 'targets', 'classified', 'profile', 'readonly') +
        (('alias',) if 'alias' in request else ()) +
        (('initial_namespaces',) if 'initial_namespaces' in request else ()))
    if (record['kind'] not in ('lifecycle_start', 'lifecycle_reboot_hard') or
            type(request['version']) is not int or request['version'] != 1 or
            request['operation_id'] != record['id'] or request['host'] != record['admitted_host'] or
            request['binding'] not in record['action_receipts']['local_power']['bindings'] or
            request['bdm_uuid'] != request['binding']['uuid'] or
            type(request['readonly']) is not bool):
        common.conflict()
    common.uuid(request['operation_id']); common.uuid(request['bdm_uuid'])
    common.identity(request['host'])
    ci = request['binding']['connection_info']
    if (ci.get('driver_volume_type') != 'nvmeof' or
            ci['data']['vol_uuid'] != request['binding']['volume_id'] or
            request['readonly'] != (ci['data'].get('access_mode') == 'ro')):
        common.conflict()
    md.resource_keys(ci, request['name'], request['targets'], request['classified'])
    if (len(request['name']) >= 32 or request['name'][2:].isdigit() and
            int(request['name'][2:]) > 2 ** 20 - 1):
        common.conflict()
    ordinary_md_profile.validate(request['profile'])
    if 'initial_namespaces' in request:
        from nova.compute import ordinary_power_contract
        initial = request['initial_namespaces']
        replicas = md.targets(ci)
        if (request['classified'] is not None or not isinstance(initial, list) or
                len(initial) != len(replicas) or not any(item is None for item in initial)):
            common.conflict()
        for target_ci, observed, target in zip(replicas, initial, request['targets']):
            if observed is not None:
                ordinary_power_contract.nvme_evidence(target_ci, observed)
                if any(observed[key] != value for key, value in target.items()):
                    common.conflict()
    if 'alias' in request:
        alias_contract.validate(request['alias'])
        if (request['alias']['name'] != request['name'] or
                request['alias']['alias'] != ci['data']['alias'] or
                any(request['alias']['before']['context'][key] != request['profile']['context'][key]
                    for key in ('boot_id', 'namespace'))):
            common.conflict()


def _classified(request, value):
    keys = md.resource_keys(request['binding']['connection_info'], request['name'],
                            request['targets'], value)
    initial = request.get('initial_namespaces')
    if initial is not None and any(old is not None and old != current for old, current in
                                  zip(initial, value['namespaces'])):
        common.conflict()
    return keys


def _result(request, action, intent, value):
    ci, classified, previous = request['binding']['connection_info'], intent['classified'], intent['previous']
    if action == 'ordinary_md_classify':
        if request['classified'] is not None or previous is not None or classified is not None:
            common.conflict()
        _classified(request, value)
        return
    if classified is None:
        common.conflict()
    _classified(request, classified)
    if action == 'ordinary_md_start':
        common.exact(value, ('written', 'array') +
            (('alias_observation',) if 'alias' in request else ()))
        if 'alias' in request:
            alias_contract.realization(request['alias'], value['alias_observation'], started=True)
        if previous is None:
            common.conflict()
        md.started(ci, classified, request['name'], previous, value['array'])
        count = len(b'readonly\n' if request['readonly'] else b'active\n')
    else:
        common.exact(value, ('written', 'prefix'))
        if action == 'ordinary_md_allocate':
            if previous is not None or intent['index'] is not None:
                common.conflict()
            md.setup_prefix(ci, classified, request['name'], value['prefix'], None)
            count = len(request['name'].encode('ascii')) + 1
        elif action == 'ordinary_md_metadata':
            if previous is None or intent['index'] is not None:
                common.conflict()
            md.setup_prefix(ci, classified, request['name'], value['prefix'], 0, previous)
            count = len(classified['metadata_version']) + 1
        elif action == 'ordinary_md_member':
            index = intent['index']
            if previous is None or type(index) is not int or not 0 <= index < len(classified['members']):
                common.conflict()
            md.setup_prefix(ci, classified, request['name'], value['prefix'], index + 1, previous)
            selected = sorted(classified['members'], key=lambda item:
                item['member']['public']['metadata']['identity']['role'])[index]['member']['block']
            count = len(('%s:%s\n' % (selected['major'], selected['minor'])).encode('ascii'))
        else:
            common.conflict()
    if type(value['written']) is not int or value['written'] != count:
        common.conflict()


def _confirmed(record, phase, intent, checker=None):
    state = record['phases'].get(phase)
    if state is None:
        return None
    if state['state'] not in ('DISPATCHED', 'UNKNOWN', 'CONFIRMED'):
        common.conflict()
    if state['intent']['arguments'] != intent or state['hash'] != common.digest(state['intent']):
        common.conflict()
    grant = state['grant']
    if (grant['token_id'] != record['id'] or grant['phase'] != phase or
            grant['seal_hash'] != state['hash'] or grant['owner_generation'] != record['owner_generation'] or
            type(grant['revision']) is not int or not 1 <= grant['revision'] <= record['revision']):
        common.conflict()
    if state['state'] != 'CONFIRMED':
        return None
    value = common.output(record, phase)
    receipt = record['phase_results'][phase]
    if (receipt['grant'] != grant or receipt['dispatch_revision'] != grant['revision'] or
            receipt['owner_generation'] != grant['owner_generation']):
        common.conflict()
    if checker is None:
        _result(intent['request'], phase.split(':')[0], intent, value)
    else:
        checker(phase, intent, value)
    return copy.deepcopy(value)


def phases(record, request):
    validate(record, request)
    output, classified, previous = [], request['classified'], None
    def append(action, index=None):
        phase = action + ':' + request['bdm_uuid'] + (':' + str(index) if index is not None else '')
        intent = dict(request=copy.deepcopy(request), classified=copy.deepcopy(classified),
                      previous=copy.deepcopy(previous), index=index)
        output.append((phase, intent))
        return _confirmed(record, phase, intent)
    if classified is None:
        classified = append('ordinary_md_classify')
    value = append('ordinary_md_allocate')
    previous = value['prefix'] if value is not None else None
    value = append('ordinary_md_metadata')
    previous = value['prefix'] if value is not None else None
    for index in range(len(request['targets'])):
        value = append('ordinary_md_member', index)
        previous = value['prefix'] if value is not None else None
    append('ordinary_md_start')
    return output


def result(record, phase, intent, value):
    common.exact(intent, ('request', 'classified', 'previous', 'index'))
    expected = dict(phases(record, intent['request']))
    if phase not in expected or intent != expected[phase]:
        common.conflict()
    _result(intent['request'], phase.split(':')[0], intent, value)


def plan(record, value):
    """A current BDM's retained or restored array and fixed alias children."""
    common.exact(value, ('version', 'operation_id', 'host', 'bdm_uuid', 'binding',
                         'alias', 'setup', 'evidence'))
    if (type(value['version']) is not int or value['version'] != 1 or
            record['kind'] not in ('lifecycle_start', 'lifecycle_reboot_hard') or
            value['operation_id'] != record['id'] or value['host'] != record['admitted_host'] or
            value['binding'] not in record['action_receipts']['local_power']['bindings'] or
            value['bdm_uuid'] != value['binding']['uuid']):
        common.conflict()
    common.uuid(value['operation_id']); common.uuid(value['bdm_uuid'])
    common.identity(value['host'])
    ci = value['binding']['connection_info']
    alias_contract.validate(value['alias'])
    if ci['data']['alias'] != value['alias']['alias'] or ci['data']['vol_uuid'] != value['binding']['volume_id']:
        common.conflict()
    if value['setup'] is not None:
        validate(record, value['setup'])
        if (any(value['setup'][key] != value[key] for key in
                ('operation_id', 'host', 'bdm_uuid', 'binding', 'alias')) or
                value['evidence'] is not None):
            common.conflict()
    else:
        md.evidence(ci, value['evidence'])
        if value['evidence']['path'] != '/dev/' + value['alias']['name']:
            common.conflict()


def _alias_result(phase, intent, value):
    if intent['ready'] is None or intent['evidence'] is None:
        common.conflict()
    if phase.startswith('ordinary_md_directory:'):
        alias_contract.directory_result(intent['plan']['alias'], intent['ready'], value)
    elif phase.startswith('ordinary_md_alias:'):
        alias_contract.alias_result(intent['plan']['alias'], intent['ready'], value)
    else:
        common.conflict()


def _steps(record, value, parents):
    plan(record, value)
    output, ready, evidence = [], value['alias']['before'], value['evidence']
    if value['setup'] is not None:
        output = phases(record, value['setup'])
        started = _confirmed(record, *output[-1])
        ready = started['alias_observation'] if started is not None else None
        evidence = None
        if started is not None:
            classified = output[-1][1]['classified']
            array = started['array']
            evidence = dict(version=1, path=array['path'], block=array['block'],
                array=array, namespaces=classified['namespaces'])
            md.evidence(value['binding']['connection_info'], evidence)
    before = value['alias']['before']
    if before['directory'] is None:
        inherited, blocked = None, False
        for previous, state, directory in parents:
            initial = previous['alias']['before']
            if (initial['directory'] is not None or initial['base'] != before['base'] or
                    initial['context'] != before['context']):
                continue
            if state in ('DISPATCHED', 'UNKNOWN'):
                blocked = True
                continue
            if directory is None:
                continue
            if inherited is not None and inherited != directory:
                common.conflict()
            inherited = directory
        if blocked:
            ready = None
        if inherited is not None and ready is not None:
            ready = copy.deepcopy(ready)
            if ready['directory'] not in (None, inherited):
                common.conflict()
            ready['directory'], ready['credentials'] = copy.deepcopy(inherited), None
            alias_contract.observation(ready, value['alias']['name'])
    for action in ('ordinary_md_directory', 'ordinary_md_alias'):
        phase = action + ':' + value['bdm_uuid']
        intent = dict(plan=copy.deepcopy(value), ready=copy.deepcopy(ready),
                      evidence=copy.deepcopy(evidence))
        output.append((phase, intent))
        confirmed = _confirmed(record, phase, intent, _alias_result)
        ready = confirmed['observation'] if confirmed is not None else None
    return output



def steps(record, value):
    # Iterative sealed order: no recursive sibling traversal or newest-path
    # choice. Only positively confirmed preceding directory outputs contribute.
    volumes = record['action_receipts'].get('start', {}).get('volumes')
    sequence = [value] if volumes is None else [v['md_plan'] for v in volumes
                                               if v.get('md_plan') is not None]
    if len(sequence) > 4096:
        common.conflict()
    parents = []
    for previous in sequence:
        output = _steps(record, previous, parents)
        if previous['bdm_uuid'] == value['bdm_uuid']:
            if previous != value:
                common.conflict()
            return output
        phase, intent = output[-2]
        confirmed = _confirmed(record, phase, intent, _alias_result)
        state = record['phases'].get(phase)
        parents.append((previous, state['state'] if state is not None else None,
                        confirmed['observation']['directory'] if confirmed is not None else None))
    common.conflict()


def step_result(record, phase, intent, output):
    if 'request' in intent:
        result(record, phase, intent, output)
        return
    common.exact(intent, ('plan', 'ready', 'evidence'))
    expected = dict(steps(record, intent['plan']))
    if expected.get(phase) != intent:
        common.conflict()
    _alias_result(phase, intent, output)
