# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Named external peers for actual ordinary TPM lifecycle tests."""
from unittest import mock

from lxml import etree
from oslo_utils.fixture import uuidsentinel as uuids

from nova.virt.libvirt import driver


class OrdinaryTpmPeer:
    def __init__(self, testcase, lost=None):
        self.testcase = testcase
        self.lost = lost
        self.secrets, self.calls, self.key_calls = {}, [], []
        self.key_id = uuids.tpm_key
        self.value = b'synthetic-tpm-passphrase'
        testcase.flags(swtpm_enabled=True, group='libvirt')
        flavor = testcase.instance.flavor.obj_clone()
        flavor.extra_specs = dict(flavor.extra_specs,
            **{'hw:tpm_model': 'tpm-tis', 'hw:tpm_version': '2.0'})
        testcase.instance.flavor = flavor
        testcase.instance.system_metadata['vtpm_secret_uuid'] = self.key_id
        testcase.instance.save()
        testcase.stub_out('nova.crypto._get_key_manager',
            lambda: mock.Mock(get=self.fetch))
        connection = testcase.driver._host.get_connection()
        connection.secretLookupByUUIDString = lambda ident: self.lookup(self.secrets.get(ident))
        connection.secretLookupByUsage = lambda kind, usage: self.lookup(next(
            (secret for secret in self.secrets.values()
             if secret.usageType() == kind and secret.usageID() == usage), None))
        connection.secretDefineXML = self.define_secret
        original = connection.defineXML
        def define_guest(xml):
            domain = original(xml)
            launch = domain.createWithFlags
            def create(flags):
                testcase.assertIn(self.key_id, self.secrets,
                    'TPM secret must be defined before guest launch')
                testcase.assertEqual(self.value, self.secrets[self.key_id].value)
                result = launch(flags)
                if self.lost == "launch":
                    raise TimeoutError("TPM guest launch result lost")
                return result
            domain.createWithFlags = create
            return domain
        connection.defineXML = define_guest

    def fetch(self, context, identifier):
        self.testcase.assertEqual(self.key_id, identifier)
        self.key_calls.append(identifier)
        return mock.Mock(id=identifier, get_encoded=lambda: self.value)

    def lookup(self, secret):
        if secret is None:
            error = driver.libvirt.libvirtError('secret absent')
            error.err = (driver.libvirt.VIR_ERR_NO_SECRET,)
            raise error
        return secret

    def define_secret(self, xml):
        peer = self
        root = etree.fromstring(xml.encode())
        class Secret:
            value = None
            def UUIDString(self):
                return root.findtext('uuid')
            def usageID(self):
                return root.findtext('./usage/name')
            def usageType(self):
                return driver.libvirt.VIR_SECRET_USAGE_TYPE_VTPM
            def XMLDesc(self, flags=0):
                return xml
            def setValue(self, value):
                peer.calls.append('value')
                self.value = value
                if peer.lost == "value":
                    raise RuntimeError("TPM value lost " + value.decode())
                return 0
            def undefine(self):
                peer.calls.append('undefine')
                del peer.secrets[self.UUIDString()]
                if peer.lost == "undefine":
                    raise TimeoutError("TPM undefine result lost")
                return 0
        peer.testcase.assertEqual({'private': 'yes', 'ephemeral': 'yes'}, dict(root.attrib))
        peer.testcase.assertEqual(peer.key_id, root.findtext('uuid'))
        peer.testcase.assertEqual(peer.testcase.instance.uuid, root.findtext('./usage/name'))
        peer.testcase.assertEqual('vtpm', root.find('usage').get('type'))
        secret = Secret()
        self.secrets[secret.UUIDString()] = secret
        self.calls.append('define')
        if self.lost == "define":
            raise TimeoutError("TPM define result lost")
        return secret

    def retain(self):
        from nova.virt.libvirt import config
        secret = config.LibvirtConfigSecret()
        secret.uuid = self.key_id
        secret.usage_id = self.testcase.instance.uuid
        secret.usage_type = 'vtpm'
        secret.private = secret.ephemeral = True
        retained = self.define_secret(secret.to_xml())
        retained.value = b'previous-passphrase'
        self.calls.clear()
        return retained
