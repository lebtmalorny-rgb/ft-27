# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Public old-format Ceph export to complete numeric monitor realization."""
import copy
import ipaddress
import re

from nova.compute import device_mutation_contract as common


def parse(export):
    if (not isinstance(export, str) or not 1 <= len(export) <= 4096 or
            '\0' in export or ':/' not in export):
        common.conflict()
    monitors, path = export.split(':/', 1)
    tokens = []
    for token in re.split('[,; /]+', monitors):
        if not token:
            continue
        bracketed, service = token.startswith('['), None
        if bracketed:
            match = re.fullmatch(r'\[([^\[\]]+)\](?::([^:]*))?', token)
            if match is None:
                common.conflict()
            host, service = match.groups()
        elif token.count(':') == 1:
            host, service = token.split(':')
        else:
            host = token
        service = service or None
        if (not re.fullmatch(r'[A-Za-z0-9_.:-]{1,253}', host) or
                (service is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', service))):
            common.conflict()
        tokens.append(dict(host=host, service=service, bracketed=bracketed))
    if not 1 <= len(tokens) <= 31:
        common.conflict()
    return tokens, '/' + path


def _numeric(address):
    if not isinstance(address, str) or '%' in address:
        common.conflict()
    try:
        return ipaddress.ip_address(address)
    except ValueError:
        common.conflict()


def realization(export, answers):
    tokens, path = parse(export)
    if not isinstance(answers, list) or len(answers) != len(tokens):
        common.conflict()
    rendered = []
    for token, addresses in zip(tokens, answers):
        if not isinstance(addresses, list) or not addresses:
            common.conflict()
        bracketed = token['bracketed']
        try:
            original_ip = ipaddress.ip_address(token['host'])
        except ValueError:
            original_ip = None
        for address in addresses:
            common.exact(address, ('family', 'address', 'port'))
            number = _numeric(address['address'])
            port = address['port']
            if (address['family'] != ('ipv4' if number.version == 4 else 'ipv6') or
                    type(port) is not int or not 0 <= port <= 65535 or
                    (original_ip is not None and number != original_ip) or
                    (token['service'] is None and port != 0) or
                    (token['service'] is not None and token['service'].isdigit() and
                     port != int(token['service']))):
                common.conflict()
            # Ceph19.2 resolve_addrs retains bracket mode after an IPv6 answer
            # for the remaining answers of this same input token.
            bracketed = bracketed or number.version == 6
            text = '[' + str(number) + ']' if bracketed else str(number)
            if token['service'] is not None:
                text += ':' + str(port)
            rendered.append(text)
            if len(rendered) > 31:
                common.conflict()
    return dict(version=1, original=export, tokens=tokens, path=path,
                answers=copy.deepcopy(answers), source=','.join(rendered) + ':' + path)


def validate(value):
    common.exact(value, ('version', 'original', 'tokens', 'path', 'answers', 'source'))
    if type(value['version']) is not int or value != realization(value['original'], value['answers']):
        common.conflict()
