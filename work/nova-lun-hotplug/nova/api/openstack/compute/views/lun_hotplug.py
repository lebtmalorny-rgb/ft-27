# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at http://www.apache.org/licenses/LICENSE-2.0

"""Explicit public projection; protected journal payloads never leave cells."""


SAFE_REASONS = frozenset(('attach_rejected', 'detach_rejected',
                          'attach_uncertain', 'detach_uncertain'))


def operation(value):
    result = {name: value[name] for name in (
        'id', 'volume_id', 'kind', 'status', 'phase', 'revision')}
    reason = value['reason_code']
    result['reason_code'] = reason if reason in SAFE_REASONS else None
    for name in ('created_at', 'updated_at'):
        timestamp = value[name]
        result[name] = timestamp.isoformat() if timestamp else None
    return result
