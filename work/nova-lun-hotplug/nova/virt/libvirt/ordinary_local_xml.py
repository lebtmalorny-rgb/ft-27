# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Corroborate local backing XML against a freshly pinned native graph."""
import copy
import posixpath

from lxml import etree

from nova.compute import device_mutation_contract as common
from nova import exception
from nova.privsep import ordinary_local_file as local
from nova.virt.libvirt import ordinary_swap_xml as xml


def encryption(disk):
    """Return explicit LUKS1 layer/secret references, never key material.

    Only the actual Nova file-image producer's UUID/passphrase form is in
    this profile. This does not look up, create, delete or authorize secrets.
    """
    result, current = {}, disk
    for depth in range(200):
        node = xml._single(current, 'source', True)
        if current.get('type') != 'file' or node.find('dataStore') is not None:
            raise exception.DeviceMutationUnsupported()
        if current.find('dataStore') is not None or current.find('mirror') is not None:
            common.conflict()
        if any(child.tag != 'encryption' for child in node):
            common.conflict()
        candidates = current.findall('encryption') + node.findall('encryption')
        if len(candidates) > 1:
            common.conflict()
        if candidates:
            crypto = candidates[0]
            if 'format' not in crypto.attrib or set(crypto.attrib) - {'format', 'engine'}:
                common.conflict()
            if crypto.get('format') != 'luks' or crypto.get('engine') not in (None, 'qemu'):
                raise exception.DeviceMutationUnsupported()
            secret = xml._single(crypto, 'secret', True)
            if (len(crypto) != 1 or crypto.text and crypto.text.strip() or
                    set(secret.attrib) != {'type', 'uuid'} or secret.get('type') != 'passphrase' or
                    len(secret) or secret.text and secret.text.strip()):
                common.conflict()
            common.uuid(secret.get('uuid'))
            result[depth] = secret.get('uuid')
        backing = xml._single(current, 'backingStore')
        if backing is None or not len(backing):
            return result
        current = backing
    common.conflict()


def source(disk, observed):
    path = xml._single(disk, 'source', True).get('file')
    fmt = xml._single(disk, 'driver', True).get('type')
    profiles = encryption(disk)
    local.validate(observed, path, fmt, sorted(profiles))
    result = copy.deepcopy(disk)
    # The generic source parser remains plaintext-only. Strip the already
    # checked crypto nodes only in the private copy and retain the references
    # in the semantic comparison result alongside the complete native graph.
    for container in [result] + result.findall('.//backingStore'):
        node = xml._single(container, 'source')
        for parent in (container, node):
            if parent is not None:
                for crypto in parent.findall('encryption'):
                    parent.remove(crypto)
    current = result
    for item in observed['nodes'][1:]:
        canonical = posixpath.join(item['directory']['resolved'], item['node']['name'])
        backing = xml._single(current, 'backingStore')
        if backing is None:
            # An omitted XML suffix is supplied only in this private comparison
            # copy. The Guest XML and all actual libvirt indices are untouched.
            backing = etree.SubElement(current, 'backingStore', type='file')
            etree.SubElement(backing, 'format', type=item['format'])
            etree.SubElement(backing, 'source', file=canonical)
        else:
            # An explicitly empty backingStore declares a terminal image.
            if (backing.get('type') != 'file' or set(backing.attrib) - {'type', 'index'} or
                    any(child.tag not in ('source', 'format', 'backingStore') for child in backing) or
                    backing.text and backing.text.strip()):
                common.conflict()
            node = xml._single(backing, 'source', True)
            format_node = xml._single(backing, 'format', True)
            if (set(node.attrib) != {'file'} or len(node) or node.text and node.text.strip() or
                    node.get('file') not in (item['source'], canonical) or
                    format_node.get('type') != item['format']):
                common.conflict()
            # The exact header path can contain '..'. Compare only after the
            # native reader has resolved and pinned its actual parent directory.
            node.set('file', canonical)
        current = backing
    terminal = xml._single(current, 'backingStore')
    if terminal is not None and (terminal.attrib or len(terminal) or terminal.text and terminal.text.strip()):
        common.conflict()
    return dict(source=xml._source(result)[0], encryption=profiles)
