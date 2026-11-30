# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Fixed, qualified os-vif helper bodies with invocation-local strict I/O.

No module globals or installed function objects are changed. The privileged
entrypoint accepts only this finite helper set, never code or module names.
"""
import copy
import functools
from importlib import metadata
import inspect
import re
import types

from oslo_concurrency import lockutils
from oslo_concurrency import processutils
from oslo_privsep import priv_context
from vif_plug_linux_bridge import iptables
from vif_plug_linux_bridge import linux_net as bridge_net
from vif_plug_ovs import linux_net as ovs_net
# Import through the selected installed plugin first: os-vif deliberately
# rejects direct first imports of its private implementation.
from os_vif.internal.ip.linux import impl_pyroute2
from os_vif import exception as osv_exception

from nova import exception
import nova.privsep


DEPENDENCIES = {'os-vif': '4.1.0', 'pyroute2': '0.8.1',
                'oslo.privsep': '3.6.0', 'oslo.concurrency': '7.1.0'}
_MODULES = {'ovs': ovs_net, 'bridge': bridge_net, 'iptables': iptables}
_FUNCTIONS = {
    'ovs': {
        'delete_net_dev': ('dev',),
        'create_veth_pair': ('dev1_name', 'dev2_name', 'mtu'),
        'update_veth_pair': ('dev1_name', 'dev2_name', 'mtu'),
        'ensure_bridge': ('bridge',), 'delete_bridge': ('bridge', 'dev'),
        'add_bridge_port': ('bridge', 'dev'), 'set_device_mtu': ('dev', 'mtu'),
        'set_interface_state': ('interface_name', 'port_state'),
        '_update_device_mtu': ('dev', 'mtu'), '_disable_ipv6': ('bridge',),
        '_arp_filtering': ('bridge',),
    },
    'bridge': {
        'ensure_vlan_bridge': ('vlan_num', 'bridge', 'bridge_interface',
                               'net_attrs', 'mac_address', 'mtu'),
        '_ensure_vlan_privileged': ('vlan_num', 'bridge_interface',
                                    'mac_address', 'mtu'),
        'ensure_bridge': ('bridge', 'interface', 'net_attrs', 'gateway',
                           'filtering', 'mtu'),
        '_ensure_bridge_privileged': ('bridge', 'interface', 'net_attrs',
                                      'gateway', 'filtering', 'mtu'),
        '_set_device_mtu': ('dev', 'mtu'), '_disable_ipv6': ('bridge',),
        '_arp_filtering': ('bridge',),
        '_update_bridge_routes': ('interface', 'bridge'),
        '_ip_bridge_cmd': ('action', 'params', 'device'),
        '_ensure_bridge_filtering': ('bridge', 'gateway'),
    },
    'iptables': {'iptables_save': (), 'ip6tables_save': (),
                 'iptables_restore': ('input',),
                     'ip6tables_restore': ('input',)},
}
_PRIVILEGED = {
    'ovs': {'delete_net_dev', 'create_veth_pair', 'update_veth_pair',
            'ensure_bridge', 'delete_bridge', 'add_bridge_port',
            'set_device_mtu', 'set_interface_state'},
    'bridge': {'ensure_vlan_bridge', '_ensure_bridge_privileged'},
    'iptables': set(_FUNCTIONS['iptables']),
}
_LOCKS = {('bridge', '_ensure_vlan_privileged'): 'nova-lock_vlan',
          ('bridge', 'ensure_bridge'): 'nova-lock_bridge',
          ('iptables', '_apply'): 'nova-iptables'}


class StrictIP(impl_pyroute2.PyRoute2):
    def _ip_link(self, ip, command, check_exit_code, **kwargs):
        return ip.link(command, **kwargs)

    def lookup_interface(self, ip, link):
        indexes = ip.link_lookup(ifname=link)
        if not indexes:
            raise osv_exception.NetworkInterfaceNotFound(interface=link)
        if len(indexes) != 1:
            raise exception.DeviceMutationConflict()
        return indexes[0]

    def exists(self, device):
        with impl_pyroute2.iproute.IPRoute() as ip:
            # Inherited lookup_interface translates every NetlinkError into
            # not-found. Only a successful empty lookup proves absence.
            return bool(ip.link_lookup(ifname=device))


class _StrictProcess:
    def __getattr__(self, name):
        return getattr(processutils, name)

    def execute(self, *args, **kwargs):
        kwargs.update(attempts=1, delay_on_retry=False, check_exit_code=True)
        return processutils.execute(*args, **kwargs)


def _body(family, name, value):
    if name in _PRIVILEGED.get(family, ()):
        context = _MODULES[family].privsep.vif_plug
        if (type(value) is not functools.partial or len(value.args) != 1 or
                value.keywords or value.func.__self__ is not context or
                value.func.__func__ is not priv_context.PrivContext._wrap or
                not context.is_entrypoint(value)):
            raise exception.DeviceMutationUnsupported()
        value = value.args[0]
    lock = _LOCKS.get((family, name))
    if lock:
        wrapped = getattr(value, '__wrapped__', None)
        if wrapped is None:
            raise exception.DeviceMutationUnsupported()
        expected = lockutils.synchronized(lock, external=True)(wrapped)
        actual_vars = inspect.getclosurevars(value).nonlocals
        expected_vars = inspect.getclosurevars(expected).nonlocals
        if (value.__code__ is not expected.__code__ or
                actual_vars != expected_vars):
            raise exception.DeviceMutationUnsupported()
        value = wrapped
    if (type(value) is not types.FunctionType or value.__name__ != name or
            value.__module__ != _MODULES[family].__name__):
        raise exception.DeviceMutationUnsupported()
    return value


def qualify():
    try:
        versions = {name: metadata.version(name) for name in DEPENDENCIES}
        if versions != DEPENDENCIES:
            raise exception.DeviceMutationUnsupported()
    except metadata.PackageNotFoundError:
        raise exception.DeviceMutationUnsupported()
    for family, names in _FUNCTIONS.items():
        for name, parameters in names.items():
            body = _body(family, name, getattr(_MODULES[family], name))
            if tuple(inspect.signature(body).parameters) != parameters:
                raise exception.DeviceMutationUnsupported()
    for cls, methods in {
        iptables.IptablesManager: {
            '__init__': ('self', 'use_ipv6', 'iptables_top_regex',
                         'iptables_bottom_regex', 'iptables_drop_action',
                         'forward_bridge_interface'),
            '_apply': ('self',),
            'get_gateway_rules': ('self', 'bridge'),
            '_modify_rules': ('self', 'current_lines', 'table', 'table_name'),
        },
        iptables.IptablesTable: {
            'add_rule': ('self', 'chain', 'rule', 'wrap', 'top'),
            '_wrap_target_chain': ('self', 's'),
        },
        iptables.IptablesRule: {'__repr__': ('self',)},
    }.items():
        for name, parameters in methods.items():
            body = _body('iptables', name, getattr(cls, name))
            if tuple(inspect.signature(body).parameters) != parameters:
                raise exception.DeviceMutationUnsupported()
    for name, parameters in {
        '_ip_link': ('self', 'ip', 'command', 'check_exit_code', 'kwargs'),
        'lookup_interface': ('self', 'ip', 'link'), 'exists': ('self',
            'device'),
        'set': ('self', 'device', 'check_exit_code', 'state', 'mtu', 'address',
                'promisc', 'master'),
        'add': ('self', 'device', 'dev_type', 'check_exit_code', 'peer',
            'link',
                'vlan_id', 'ageing'),
        'delete': ('self', 'device', 'check_exit_code'),
    }.items():
        if tuple(inspect.signature(getattr(impl_pyroute2.PyRoute2,
                name)).parameters) != parameters:
            raise exception.DeviceMutationUnsupported()


def rebind(body, namespace):
    """Reuse a qualified installed code object, with a private globals map."""
    value = types.FunctionType(body.__code__, namespace, body.__name__,
                               body.__defaults__, body.__closure__)
    value.__kwdefaults__ = body.__kwdefaults__
    return value


_CALLER_CONFIG = object()


def helper_module(family, *, privileged=False, filter_config=_CALLER_CONFIG):
    qualify()
    if family not in _MODULES:
        raise exception.DeviceMutationUnsupported()
    namespace = dict(vars(_MODULES[family]))
    namespace.update(ip_lib=StrictIP(), processutils=_StrictProcess())
    for name in _FUNCTIONS[family]:
        body = _body(family, name, getattr(_MODULES[family], name))
        if name in _PRIVILEGED[family] and not privileged:
            def remote(*args, _name=name, **kwargs):
                return network_helper(family, _name, args, kwargs)
            value = remote
        else:
            value = rebind(body, namespace)
        lock = _LOCKS.get((family, name))
        if lock:
            value = lockutils.synchronized(lock, external=True)(value)
        namespace[name] = value
    if family == 'bridge':
        config = filter_config
        if config is _CALLER_CONFIG:
            manager = bridge_net._IPTABLES_MANAGER
            config = None if manager is None else {
                'binary_name': iptables.binary_name,
                'use_ipv6': manager.use_ipv6,
                'drop_action': manager.iptables_drop_action,
                'top_regex': manager.iptables_top_regex or None,
                'bottom_regex': manager.iptables_bottom_regex or None,
                'forward_interfaces': list(manager.forward_bridge_interface),
            }
        if config is not None:
            _filter_config(config)
            config = copy.deepcopy(config)

        def filtering(bridge, gateway):
            if privileged:
                return _bridge_filter(config, bridge, gateway)
            return bridge_filter(config, bridge, gateway)
        namespace['_ensure_bridge_filtering'] = filtering
        if not privileged:
            def ensure_bridge(bridge, interface, net_attrs=None, gateway=True,
                              filtering=True, mtu=None):
                return bridge_operation(config, 'bridge', bridge, interface,
                    net_attrs=net_attrs, gateway=gateway,
                    filtering=filtering, mtu=mtu)

            def ensure_vlan_bridge(vlan_num, bridge, bridge_interface,
                                   net_attrs=None, mac_address=None, mtu=None):
                return bridge_operation(config, 'vlan', bridge,
                    bridge_interface, vlan=vlan_num, net_attrs=net_attrs,
                    mac=mac_address, mtu=mtu)
            # No caller-side external bridge lock: a timeout cannot prove the
            # remote bridge helper has released its critical section.
            namespace['ensure_bridge'] = ensure_bridge
            namespace['ensure_vlan_bridge'] = ensure_vlan_bridge
    return types.SimpleNamespace(**namespace)


@nova.privsep.sys_admin_pctxt.entrypoint
def network_helper(family, name, args, kwargs):
    # Re-qualify in the privileged process; caller qualification does not
    # establish which dependency code is loaded on the other side.
    qualify()
    if (family == 'bridge' or family not in _PRIVILEGED or
            name not in _PRIVILEGED[family] or
            type(args) not in (list, tuple) or type(kwargs) is not dict):
        raise exception.DeviceMutationUnsupported()
    body = _body(family, name, getattr(_MODULES[family], name))
    inspect.signature(body).bind(*args, **kwargs)
    return getattr(helper_module(family, privileged=True), name)(*args,
        **kwargs)


def _filter_manager(config):
    # get_binary_name() is process-dependent. Bind the caller's qualified
    # namespace into every installed body that renders a chain or a rule.
    namespace = dict(vars(iptables), binary_name=config['binary_name'])

    class Rule(iptables.IptablesRule):
        __repr__ = rebind(iptables.IptablesRule.__repr__, namespace)

    namespace['IptablesRule'] = Rule

    class Table(iptables.IptablesTable):
        add_rule = rebind(iptables.IptablesTable.add_rule, namespace)
        _wrap_target_chain = rebind(
            iptables.IptablesTable._wrap_target_chain, namespace)

    namespace['IptablesTable'] = Table

    class Manager(iptables.IptablesManager):
        __init__ = rebind(iptables.IptablesManager.__init__, namespace)

    return Manager(use_ipv6=config['use_ipv6'],
                   iptables_drop_action=config['drop_action'],
                   forward_bridge_interface=config[
                       'forward_interfaces']), namespace


def _rule_text(line):
    return re.sub(r'^\[\d+:\d+\]\s*', '', line).strip()


def _ipv4_rule_comparison(text):
    # Only spelling aliases for the finite group candidates below. Exact group
    # equality rejects additional options, matches or non-default targets.
    text = text.replace(' --in-interface ', ' -i ')
    text = text.replace(' --out-interface ', ' -o ')
    return re.sub(r' -j REJECT --reject-with icmp-port-unreachable$',
                  ' -j REJECT', text)


def _filter_config(config):
    if (type(config) is not dict or set(config) != {
            'binary_name', 'use_ipv6', 'drop_action', 'top_regex',
            'bottom_regex', 'forward_interfaces'} or
            type(config['use_ipv6']) is not bool or
            not isinstance(config['binary_name'], str) or
            not re.fullmatch(r'[A-Za-z0-9_.-]{1,16}', config['binary_name']) or
            config['drop_action'] not in ('DROP', 'REJECT') or
            config['top_regex'] is not None or
            config['bottom_regex'] is not None or
            type(config['forward_interfaces']) is not list or
            not 1 <= len(config['forward_interfaces']) <= 64 or
            any(not isinstance(value, str) or not re.fullmatch(
                r'[A-Za-z0-9_.:-]{0,15}', value)
                for value in config['forward_interfaces'])):
        raise exception.DeviceMutationUnsupported()


@lockutils.synchronized('nova-iptables', external=True)
def _bridge_filter(config, bridge, gateway):
    qualify()
    _filter_config(config)
    if (not isinstance(bridge, str) or
            not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', bridge) or
            (type(gateway) is not bool and gateway is not None)):
        raise exception.DeviceMutationUnsupported()
    manager, namespace = _filter_manager(config)
    baseline = copy.deepcopy(manager)
    helpers = helper_module('iptables', privileged=True)
    namespace.update({name: getattr(helpers, name)
                      for name in _FUNCTIONS['iptables']})
    namespace['binary_name'] = config['binary_name']
    rewrite = rebind(iptables.IptablesManager._modify_rules, namespace)
    prefix = re.escape(config['binary_name'])
    first_rule = re.compile(
        r'-A ' + prefix + r'-FORWARD (?:--in-interface|-i) '
        r'([A-Za-z0-9_.:-]{1,15})(?: .*)')

    def group_rules(other, gateway_mode, action):
        source, unused = _filter_manager(dict(config, drop_action=action))
        rules = (source.get_gateway_rules(other) if gateway_mode else
                 [('FORWARD', '--in-interface %s -j %s' % (other, action))])
        rules.append(('FORWARD', '--out-interface %s -j %s' % (other, action)))
        return ['-A %s-%s %s' % (config['binary_name'], chain, rule)
                for chain, rule in rules]

    def merge(current_lines, table, table_name):
        version = 4 if any(table is value for value in
                           manager.ipv4.values()) else 6
        base = (baseline.ipv4 if version == 4 else baseline.ipv6)[table_name]
        known = {_rule_text(str(rule)) for rule in base.rules}
        known.update(':%s-%s - [0:0]' % (config['binary_name'], chain)
                     for chain in base.chains)
        current = []
        for line in current_lines:
            if config['binary_name'] not in line:
                continue
            text = _rule_text(line)
            normalized = re.sub(r'\[\d+:\d+\]$', '[0:0]', text)
            if normalized in known:
                continue
            if version != 4 or table_name != 'filter':
                raise exception.DeviceMutationUnsupported()
            current.append(_ipv4_rule_comparison(text))
        wanted = list(table.rules[len(base.rules):])
        table.rules = list(table.rules[:len(base.rules)])
        replaced, seen = False, set()
        while current:
            match = first_rule.fullmatch(current[0])
            if match is None or match[1] in seen:
                raise exception.DeviceMutationUnsupported()
            other = match[1]
            candidates = [group_rules(other, mode, action)
                          for mode in (False, True)
                          for action in ('DROP', 'REJECT')]
            group = next((rules for rules in candidates
                          if current[:len(rules)] == [
                              _ipv4_rule_comparison(rule)
                              for rule in rules]), None)
            if group is None:
                # Never drop an unrecognized line from the owned namespace.
                raise exception.DeviceMutationUnsupported()
            if other == bridge:
                table.rules.extend(wanted)
                replaced = True
            else:
                for text in group:
                    table.add_rule('FORWARD', text.split(' ', 2)[2])
            seen.add(other)
            current = current[len(group):]
        if not replaced:
            table.rules.extend(wanted)
        return rewrite(manager, current_lines, table, table_name)

    # Validate both address families before the first write. The installed
    # rewrite still builds each exact payload; only I/O is staged locally.
    outputs = []
    for family in ('iptables', 'ip6tables') if config['use_ipv6'] else (
            'iptables',):
        snapshot = namespace[family + '_save']()
        restore = namespace[family + '_restore']
        namespace[family + '_save'] = lambda _snapshot=snapshot: _snapshot

        def collect(payload, _restore=restore):
            outputs.append((_restore, payload))
        namespace[family + '_restore'] = collect
    manager._modify_rules = merge
    body = _body('iptables', '_apply', iptables.IptablesManager._apply)
    manager._apply = types.MethodType(rebind(body, namespace), manager)
    helper_namespace = dict(vars(bridge_net), _IPTABLES_MANAGER=manager)
    body = _body('bridge', '_ensure_bridge_filtering',
                 bridge_net._ensure_bridge_filtering)
    rebind(body, helper_namespace)(bridge, gateway)
    for restore, payload in outputs:
        restore(payload)


@nova.privsep.sys_admin_pctxt.entrypoint
def bridge_filter(config, bridge, gateway):
    # The remote process owns the lock across read/merge/restore. A caller
    # timeout cannot release it while an earlier restore is still running.
    return _bridge_filter(config, bridge, gateway)


class _LegacyProcess(_StrictProcess):
    def execute(self, *args, **kwargs):
        try:
            return super().execute(*args, **kwargs)
        except processutils.ProcessExecutionError as error:
            # The installed TAP body catches ProcessExecutionError and tries
            # tunctl. A failed mutating command is not proof of no send.
            raise exception.DeviceMutationConflict() from error


def _legacy_helpers():
    from nova.privsep import libvirt
    from nova.privsep import linux_net
    specifications = {
        linux_net: {
            'device_exists': (False, ('device',)),
            'delete_net_dev': (False, ('dev',)),
            'delete_net_dev_escalated': (True, ('dev',)),
            'set_device_mtu': (True, ('dev', 'mtu')),
            '_set_device_enabled_inner': (False, ('dev',)),
            '_set_device_macaddr_inner': (
                False, ('dev', 'mac_addr', 'port_state')),
            'create_tap_dev': (True, ('dev', 'mac_address', 'multiqueue')),
        },
        libvirt: {'plug_midonet_vif': (True, ('port_id', 'dev')),
                  'unplug_midonet_vif': (True, ('port_id',))},
    }
    result = {}
    for module, names in specifications.items():
        namespace = dict(vars(module), processutils=_LegacyProcess())
        for name, (privileged, parameters) in names.items():
            value = getattr(module, name)
            if privileged:
                context = nova.privsep.sys_admin_pctxt
                if (type(value) is not functools.partial or
                        len(value.args) != 1 or value.keywords or
                        value.func.__self__ is not context or
                        value.func.__func__ is not
                        priv_context.PrivContext._wrap or
                        not context.is_entrypoint(value)):
                    raise exception.DeviceMutationUnsupported()
                value = value.args[0]
            if (type(value) is not types.FunctionType or
                    value.__module__ != module.__name__ or
                    value.__name__ != name or
                    tuple(inspect.signature(value).parameters) != parameters):
                raise exception.DeviceMutationUnsupported()
            namespace[name] = rebind(value, namespace)
        result[module.__name__.rsplit('.', 1)[1]] = types.SimpleNamespace(
            **namespace)
    return result['linux_net'], result['libvirt']


@nova.privsep.sys_admin_pctxt.entrypoint
def legacy_tap(action, dev, *, port_id=None, mac=None, multiqueue=False,
               mtu=None):
    """Fixed TAP/MidoNet operations with no ambiguous fallback or retry."""
    qualify()
    if (action not in ('plug_tap', 'unplug_tap', 'plug_midonet',
                       'unplug_midonet') or not isinstance(dev, str) or
            not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', dev) or
            type(multiqueue) is not bool or
            (mtu is not None and (type(mtu) is not int or mtu <= 0)) or
            (mac is not None and (not isinstance(mac, str) or
             not re.fullmatch(r'[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}', mac)))):
        raise exception.DeviceMutationUnsupported()
    if action.endswith('midonet'):
        from nova.compute import device_mutation_contract
        device_mutation_contract.uuid(port_id)
        if mac is not None or multiqueue or mtu is not None:
            raise exception.DeviceMutationUnsupported()
    elif port_id is not None or (action == 'unplug_tap' and
            (mac is not None or multiqueue or mtu is not None)):
        raise exception.DeviceMutationUnsupported()
    linux, libvirt = _legacy_helpers()
    if action == 'plug_midonet':
        linux.create_tap_dev(dev)
        libvirt.plug_midonet_vif(port_id, dev)
    elif action == 'unplug_midonet':
        libvirt.unplug_midonet_vif(port_id)
        linux.delete_net_dev(dev)
    elif action == 'plug_tap':
        linux.create_tap_dev(dev, mac, multiqueue=multiqueue)
        linux.set_device_mtu(dev, mtu)
    else:
        linux.delete_net_dev(dev)


@nova.privsep.sys_admin_pctxt.entrypoint
def bridge_operation(config, kind, bridge, interface, *, vlan=None,
                     net_attrs=None, mac=None, mtu=None, gateway=True,
                     filtering=True):
    """Keep bridge and filter work inside the remote lock lifetime."""
    qualify()
    if (kind not in ('bridge', 'vlan') or
            not isinstance(bridge, str) or
            not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', bridge) or
            (interface is not None and (not isinstance(interface, str) or
             not re.fullmatch(r'[A-Za-z0-9_.:-]{1,15}', interface))) or
            net_attrs is not None or type(filtering) is not bool or
            (type(gateway) is not bool and gateway is not None) or
            (mtu is not None and (type(mtu) is not int or mtu <= 0))):
        raise exception.DeviceMutationUnsupported()
    if kind == 'vlan':
        if (type(vlan) is not int or not 1 <= vlan <= 4094 or
                interface is None or
                (mac is not None and (not isinstance(mac, str) or
                 not re.fullmatch(r'[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}',
                     mac)))):
            raise exception.DeviceMutationUnsupported()
    elif vlan is not None or mac is not None:
        raise exception.DeviceMutationUnsupported()
    if filtering or kind == 'vlan':
        _filter_config(config)
    module = helper_module('bridge', privileged=True, filter_config=config)
    if kind == 'vlan':
        # Preserve the installed VLAN helper/lock first; then the existing
        # bridge lock encloses bridge and filter work, including late return.
        interface = module._ensure_vlan_privileged(vlan, interface, mac, mtu)
        module.ensure_bridge(bridge, interface, gateway=None)
        return interface
    return module.ensure_bridge(bridge, interface, gateway=gateway,
                                filtering=filtering, mtu=mtu)
