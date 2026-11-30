# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Protected ordinary vTPM inputs and separate native secret receipts."""
import copy

from lxml import etree
from oslo_serialization import jsonutils

from nova import objects
from nova import utils
from nova.compute import device_mutation_contract as common
from nova.compute import ordinary_xml
from nova.virt import hardware
from nova.virt.libvirt import config


def xml_value(xml):
    return etree.tostring(ordinary_xml.parse(xml), method='c14n')


def requested(record):
    inputs = record['action_receipts']['guest_inputs']
    flavor = objects.Flavor.obj_from_primitive(jsonutils.loads(inputs['flavor'])['cur'])
    image = objects.ImageMeta.from_dict(utils.get_image_from_system_metadata(inputs['system_metadata']))
    return hardware.get_vtpm_constraint(flavor, image)


def declared(record, frontend, source, enabled):
    constraint = requested(record)
    nodes = ordinary_xml.parse(frontend).findall('./devices/tpm')
    if constraint is None:
        if nodes:
            common.conflict()
        return None
    identifier = record['action_receipts']['guest_inputs']['system_metadata'].get('vtpm_secret_uuid')
    common.uuid(identifier)
    if enabled is not True or len(nodes) != 1:
        common.conflict()
    expected = config.LibvirtConfigGuestVTPM(constraint, identifier).format_dom()
    old = ordinary_xml.parse(source['config_xml']).findall('./devices/tpm') if source else []
    if len(old) > 1:
        common.conflict()
    if old:
        for child in old[0]:
            if child.tag == 'address' or (child.tag == 'alias' and child.get('name', '').startswith('ua-')):
                expected.append(copy.deepcopy(child))
    if etree.tostring(expected, method='c14n') != etree.tostring(nodes[0], method='c14n'):
        common.conflict()
    secret = config.LibvirtConfigSecret()
    secret.uuid, secret.usage_id, secret.usage_type = identifier, record['instance_uuid'], 'vtpm'
    secret.private = secret.ephemeral = True
    return dict(version=1, secret_uuid=identifier, usage_id=record['instance_uuid'],
        secret_xml=secret.to_xml(), frontend=etree.tostring(expected, encoding='unicode'), enabled=True)


def validate(record, plan):
    value = plan['tpm']
    expected = declared(record, plan['frontend'], plan['source'], True)
    if expected is None:
        if value is not None:
            common.conflict()
        return
    common.exact(value, tuple(expected) + ('mode',))
    if dict(value, mode=None) != dict(expected, mode=None) or value['mode'] not in ('absent', 'retained'):
        common.conflict()


def result(record, phase, intent, value):
    if intent != record['action_receipts']['start']['tpm'] or intent is None:
        common.conflict()
    if phase == 'ordinary_tpm_define':
        if intent['mode'] != 'absent' or value != dict(secret_uuid=intent['secret_uuid'],
                usage_id=intent['usage_id'], xml=intent['secret_xml'], outcome='defined'):
            common.conflict()
    elif phase == 'ordinary_tpm_value':
        if intent['mode'] == 'absent':
            result(record, 'ordinary_tpm_define', intent, common.output(record, 'ordinary_tpm_define'))
        if value != dict(secret_uuid=intent['secret_uuid'], outcome='initialized'):
            common.conflict()
    elif phase == 'ordinary_tpm_release':
        result(record, 'ordinary_tpm_value', intent, common.output(record, 'ordinary_tpm_value'))
        observed = common.output(record, 'ordinary_observe')['run']
        if (observed['active'] is not True or observed['raw'] != 1 or
                value != dict(secret_uuid=intent['secret_uuid'], outcome='undefined', run=observed)):
            common.conflict()
    else:
        common.conflict()
