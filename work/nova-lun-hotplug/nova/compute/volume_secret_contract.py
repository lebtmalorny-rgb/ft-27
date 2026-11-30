# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Exact shared volume-secret consumers and incomplete producers."""
import contextlib
import uuid

from lxml import etree

from oslo_concurrency import lockutils

from nova.compute import device_mutation_contract as common

KINDS = ('startup_startup', 'startup_resume', 'lifecycle_start',
         'lifecycle_reboot_hard', 'volume_attach', 'volume_attach_legacy',
         'volume_detach', 'volume_swap', 'ordinary_nvme_legacy', 'ordinary_nvme_swap', 'ordinary_nvme_attach')
GENERIC = {'volume_attach': (2, 'compute_volume_attach'),
           'volume_attach_legacy': (1, 'compute_volume_attach_legacy'),
           'volume_detach': (1, 'compute_volume_detach'),
           'volume_swap': (1, 'compute_volume_swap')}
ORDINARY = ('ordinary_crypto', 'ordinary_crypto_header', 'ordinary_crypto_open',
            'ordinary_crypto_unlink', 'ordinary_crypto_link', 'ordinary_secret_header',
            'ordinary_secret_define', 'ordinary_secret_value', 'ordinary_volume')


def secret_uuid(operation, bdm, volume):
    for value in (operation, bdm, volume):
        common.uuid(value)
    return str(uuid.uuid5(uuid.UUID(operation),
        'ordinary-native-luks1:' + bdm + ':' + volume))


def secret_xml(identifier, usage):
    common.uuid(identifier)
    common.uuid(usage)
    root = etree.Element('secret', ephemeral='no', private='no')
    etree.SubElement(root, 'uuid').text = identifier
    etree.SubElement(etree.SubElement(root, 'usage', type='volume'),
                     'volume').text = usage
    return etree.tostring(root, encoding='unicode')


def canonical_xml(value):
    return etree.tostring(etree.fromstring(value.encode(),
        etree.XMLParser(remove_blank_text=True)), method='c14n')


def _volumes(values):
    for value in values:
        common.uuid(value)
    return set(values)


def resources(record, phase, intent=None):
    kind = record['kind']
    if kind not in KINDS:
        return set()
    if intent is None:
        state = record['phases'].get(phase)
        if state is None:
            return set()
        intent = state['intent']['arguments']
    if kind in GENERIC:
        version, selected = GENERIC[kind]
        if phase != selected:
            return set()
        if (record['flow_version'] != version and not (kind == 'volume_attach'
                and record['flow_version'] == 1)):
            common.conflict()
        request = record['request']
        volume = request['volume_id']
        if kind == 'volume_swap':
            prepared = intent['prepared']
            if (prepared['old_volume_id'] != volume or
                    prepared['new_volume_id'] != request['new_volume_id']):
                common.conflict()
            return _volumes((volume, request['new_volume_id']))
        actual = (intent['binding']['volume_id'] if kind == 'volume_detach'
                  else intent['volume_id'])
        if actual != volume:
            common.conflict()
        return _volumes((volume,))
    if kind in ('startup_startup', 'startup_resume'):
        if record['request']['action'] not in ('startup', 'resume'):
            common.conflict()
        bindings = record['request']['bindings']
    else:
        if record['flow_version'] != 2:
            common.conflict()
        plan = record['action_receipts'].get('start', {})
        if 'volumes' in plan:
            prefix, separator, bdm_uuid = phase.partition(':')
            if not separator or prefix not in ORDINARY:
                return set()
            volumes = [v for v in plan['volumes'] if v['bdm_uuid'] == bdm_uuid]
            if len(volumes) != 1:
                common.conflict()
            return _volumes((volumes[0]['binding']['volume_id'],))
        bindings = record['action_receipts']['local_power']['bindings']
    if not phase.startswith('connect:'):
        return set()
    bindings = [b for b in bindings if phase == 'connect:' + b['uuid']]
    if (len(bindings) != 1 or intent['volume_id'] != bindings[0]['volume_id'] or
            intent['bdm_uuid'] != bindings[0]['uuid']):
        common.conflict()
    return _volumes((bindings[0]['volume_id'],))


def no_effect_cancelled(record):
    if (record['status'] != 'cancelled' or record['closed_at'] is None or
            record['phases'] or set(record['phase_results']) != {'completion'}):
        return False
    completion = record['phase_results']['completion']
    if set(completion) != {'outcome', 'action_key'} or completion[
            'outcome'] != 'cancelled':
        common.conflict()
    common.uuid(completion['action_key'])
    receipt = record['action_receipts'].get(completion['action_key'])
    if receipt is None:
        common.conflict()
    saved = receipt['result']
    if (saved['id'] != record['id'] or saved['status'] != 'cancelled' or
            saved['closed_at'] is None or saved['phases'] or
            saved['phase_results'] != record['phase_results']):
        common.conflict()
    return True


def exclusion(record):
    """Public volume set and distinct host-wide potential-secret exclusion."""
    if record['kind'] == 'ordinary_nvme_attach':
        from nova.compute import ordinary_nvme_attach
        state, unused_grant = ordinary_nvme_attach.state(record)
        if state == 'CONFIRMED':
            return set(), False
        return _volumes((record['request']['consumer']['volume_id'],)), False
    if record['kind'] == 'ordinary_nvme_swap':
        from nova.compute import ordinary_nvme_swap
        state, unused_grant = ordinary_nvme_swap.state(record)
        if state == 'CONFIRMED':
            return set(), False
        selected = record['request']['consumer']
        return _volumes((selected['old_volume_id'], selected['new_volume_id'])), False
    if record['kind'] == 'ordinary_nvme_legacy':
        from nova.compute import ordinary_nvme_legacy
        state, unused_grant = ordinary_nvme_legacy.state(record)
        if state == 'CONFIRMED':
            return set(), False
        volume = record['request']['consumer']['volume_id']
        return (_volumes((volume,)), False) if volume is not None else (set(), True)
    return pending(record), False


def pending(record):
    if record['kind'] in ('ordinary_nvme_legacy', 'ordinary_nvme_swap', 'ordinary_nvme_attach'):
        volumes, hostwide = exclusion(record)
        if hostwide:
            common.conflict()  # Old volume-only callers cannot drop this scope.
        return volumes
    if record['kind'] not in KINDS:
        return set()
    result = set()
    for phase, state in record['phases'].items():
        if state['state'] in ('DISPATCHED', 'UNKNOWN'):
            result.update(resources(record, phase))
    if record['kind'] in ('lifecycle_start', 'lifecycle_reboot_hard'):
        plan = record['action_receipts'].get('start', {})
        for volume in plan.get('volumes', []):
            crypto = volume['crypto']
            if crypto is not None and crypto['mode'] == 'external_new':
                from nova.compute import ordinary_power_contract
                ordinary_power_contract.crypto_intent(crypto, volume['binding'])
                if crypto['operation_id'] != record['id']:
                    common.conflict()
                if not no_effect_cancelled(record) and not external_completed(record, volume):
                    result.update(_volumes((volume['binding']['volume_id'],)))
                continue
            if crypto is None or crypto['mode'] != 'native_new':
                continue
            phase = 'ordinary_secret_value:' + volume['bdm_uuid']
            value = record['phases'].get(phase)
            if value is not None and value['state'] == 'CONFIRMED':
                initialized(record, volume)
            elif not no_effect_cancelled(record):
                result.update(_volumes((crypto['volume_id'],)))
    return result


def dispatch_resources(record, phase, intent=None):
    # Old flow1 journals can exclude historical UNKNOWN work, but today's
    # native receiver cannot execute them. This is not an upgrade path.
    if record['kind'] == 'volume_attach' and record['flow_version'] == 1:
        return set()
    return resources(record, phase, intent)


def initialized(record, volume):
    crypto = volume['crypto']
    grants = []
    for action, expected in (
            ('define', dict(secret_uuid=crypto['secret_uuid'],
                usage_id=crypto['usage_id'], xml=crypto['secret_xml'],
                outcome='defined')),
            ('value', dict(secret_uuid=crypto['secret_uuid'],
                           outcome='native_initialized'))):
        phase = 'ordinary_secret_' + action + ':' + volume['bdm_uuid']
        output = common.output(record, phase)
        state = record['phases'][phase]
        grant = state['grant']
        result = record['phase_results'][phase]
        envelope = state['intent']
        if (envelope.get('action') != 'local_start' or
                envelope.get('phase') != phase or
                envelope.get('arguments') != crypto or
                state['hash'] != common.digest(envelope) or
                grant.get('token_id') != record['id'] or
                grant.get('phase') != phase or
                grant.get('seal_hash') != state['hash'] or
                result.get('grant') != grant or
                result.get('dispatch_revision') != grant.get('revision') or
                result.get('owner_generation') != grant.get('owner_generation') or
                type(grant.get('revision')) is not int or
                type(grant.get('owner_generation')) is not int or
                output != expected):
            common.conflict()
        grants.append(grant)
    if (grants[0]['revision'] >= grants[1]['revision'] or
            grants[0]['owner_generation'] != grants[1]['owner_generation']):
        common.conflict()


def external_completed(record, volume):
    from nova.compute import ordinary_power_contract as ordinary
    if (record['status'] != 'succeeded' or record['closed_at'] is None or
            any(state['state'] != 'CONFIRMED' for state in record['phases'].values())):
        return False
    crypto = volume['crypto']
    actions = ['ordinary_crypto_header', 'ordinary_crypto_open']
    if crypto['link_before'].get('target') == crypto['publication']['raw']:
        actions.append('ordinary_crypto_unlink')
    actions.extend(('ordinary_crypto_link', 'ordinary_volume'))
    previous_revision, generation = -1, None
    for action in actions:
        arguments = volume if action == 'ordinary_volume' else crypto
        phase = action + ':' + volume['bdm_uuid']
        value = common.output(record, phase)
        state, result = record['phases'][phase], record['phase_results'][phase]
        envelope, grant = state['intent'], state['grant']
        if (envelope.get('action') != 'local_start' or envelope.get('phase') != phase or
                envelope.get('arguments') != arguments or state['hash'] != common.digest(envelope) or
                grant.get('token_id') != record['id'] or grant.get('phase') != phase or
                grant.get('seal_hash') != state['hash'] or result.get('grant') != grant or
                result.get('dispatch_revision') != grant.get('revision') or
                result.get('owner_generation') != grant.get('owner_generation') or
                type(grant.get('revision')) is not int or grant['revision'] <= previous_revision or
                type(grant.get('owner_generation')) is not int or
                generation is not None and grant['owner_generation'] != generation):
            common.conflict()
        ordinary.result(record, phase, arguments, value)
        previous_revision, generation = grant['revision'], grant['owner_generation']
    return True


@contextlib.contextmanager
def gate(host, volumes):
    common.identity(host)
    with contextlib.ExitStack() as stack:
        for volume in sorted(_volumes(volumes)):
            key = common.digest(dict(host=host, volume_id=volume))
            stack.enter_context(lockutils.lock('volume-secret:' + key,
                lock_file_prefix='nova-', external=True))
        yield
