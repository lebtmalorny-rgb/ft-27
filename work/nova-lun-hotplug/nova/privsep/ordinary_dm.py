# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0

"""Bounded active DM segment observations with pre-decode crypt-key erasure.

Linux dm-ioctl ABI 4.45: TABLE_STATUS, NOFLUSH, SECURE_DATA only. This is
separate from managed whole-LUN eligibility. No raw table leaves this module.
"""
import fcntl
import os
import re
import struct

from nova import exception

_SIZE = 16384
_START = 312
_TABLE = 1 << 4
_ACTIVE = 1 << 5
_NOFLUSH = 1 << 11
_SECURE = 1 << 15


def _reject():
    # Never include a value from the native payload or a lower exception.
    raise ValueError('Invalid ordinary device mapping observation')


def _wipe(buffer, start=0, end=None):
    for index in range(start, len(buffer) if end is None else end):
        buffer[index] = 0


def _key_bits(buffer, begin, end):
    """Derive nonsecret cipher policy by indexing, never copy a key token."""
    if end - begin == 1 and buffer[begin] == 45:
        return 0
    if buffer[begin] == 58:
        cursor, size = begin + 1, 0
        while cursor < end and 48 <= buffer[cursor] <= 57:
            size = size * 10 + buffer[cursor] - 48
            if size > 1024:
                _reject()
            cursor += 1
        if (not size or cursor >= end - 1 or buffer[cursor] != 58 or
                cursor == begin + 1):
            _reject()
        return size * 8
    if (not 2 <= end - begin <= 2048 or (end - begin) % 2 or
            any(not (48 <= buffer[i] <= 57 or 97 <= buffer[i] <= 102)
                for i in range(begin, end))):
        _reject()
    return (end - begin) * 4


def _framing(buffer, size, count):
    """Index mutable bytes only; collect key spans without copying payload."""
    position = _START
    end_sector = 0
    frames = []
    sensitive = []
    for index in range(count):
        if position + 40 >= size:
            _reject()
        start, sectors, status, following, name = struct.unpack_from(
            '=QQiI16s', buffer, position)
        # name is part of the fixed nonsecret target header, not its payload.
        if name == b'crypt' + b'\0' * 11:
            kind = 'crypt'
        elif name == b'linear' + b'\0' * 10:
            kind = 'linear'
        elif name == b'multipath' + b'\0' * 7:
            kind = 'multipath'
        else:
            _reject()
        limit = _START + following
        if (start != end_sector or sectors == 0 or
                start + sectors >= 1 << 64 or status != 0 or
                following % 8 or limit <= position + 40 or
                limit > (size + 7) & ~7):
            _reject()
        cursor = position + 40
        spans = []
        while cursor < min(limit, size) and buffer[cursor] != 0:
            begin = cursor
            while cursor < min(limit, size) and buffer[cursor] not in (0, 32):
                if not 33 <= buffer[cursor] <= 126:
                    _reject()
                cursor += 1
            if begin == cursor:
                _reject()
            spans.append((begin, cursor))
            if cursor < min(limit, size) and buffer[cursor] == 32:
                cursor += 1
                if (cursor == min(limit, size) or buffer[cursor] == 32 or
                        buffer[cursor] == 0 and kind != 'multipath'):
                    _reject()
        if (cursor >= min(limit, size) or buffer[cursor] != 0 or
                (cursor + 8) & ~7 != limit or
                (index == count - 1 and cursor + 1 != size)):
            _reject()
        key_size = None
        if kind == 'crypt':
            if len(spans) < 5:
                _reject()
            sensitive.append(spans[1])
            key_size = _key_bits(buffer, *spans[1])
        elif kind == 'linear' and len(spans) != 2:
            _reject()
        frames.append((kind, start, sectors, spans, key_size))
        position = limit
        end_sector += sectors
    # No payload has been copied or decoded, including earlier valid segments.
    for begin, end in sensitive:
        _wipe(buffer, begin, end)
    return frames


def _decimal(value):
    if not re.fullmatch(r'0|[1-9][0-9]{0,19}', value):
        _reject()
    result = int(value)
    if result >= 1 << 64:
        _reject()
    return result


def _number(value):
    parts = value.split(':')
    if len(parts) != 2:
        _reject()
    number = [_decimal(part) for part in parts]
    if number[0] >= 1 << 12 or number[1] >= 1 << 20:
        _reject()
    return number


def _multipath(tokens):
    """Linux v5.14 TABLE output, never INFO path state or selector guesses."""
    cursor = 0

    def take():
        nonlocal cursor
        if cursor == len(tokens):
            _reject()
        value = tokens[cursor]
        cursor += 1
        return value

    def count(maximum):
        value = _decimal(take())
        if value > maximum:
            _reject()
        return value

    features = [take() for unused in range(count(8))]
    position, seen = 0, set()
    while position < len(features):
        name = features[position]
        if name in seen:
            _reject()
        seen.add(name)
        position += 1
        if name in ('queue_if_no_path', 'retain_attached_hw_handler'):
            continue
        if position == len(features):
            _reject()
        value = features[position]
        position += 1
        if name == 'pg_init_retries':
            if not 1 <= _decimal(value) <= 50:
                _reject()
        elif name == 'pg_init_delay_msecs':
            if _decimal(value) > 60000:
                _reject()
        elif name != 'queue_mode' or value != 'bio':
            _reject()
    handler = take() if count(1) else None
    if handler is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,128}', handler):
        _reject()
    size, selected = count(64), count(64)
    if not size or not 1 <= selected <= size:
        _reject()
    groups, numbers = [], set()
    for unused in range(size):
        selector = take()
        fields = {'round-robin': 1, 'queue-length': 1, 'service-time': 2}.get(selector)
        if fields is None or count(0) != 0:
            _reject()
        paths, args = count(64), count(2)
        if not paths or args != fields:
            _reject()
        values = []
        for unused in range(paths):
            number = _number(take())
            policy = [count(1)]
            if fields == 2:
                policy.append(count(100))
            if tuple(number) in numbers:
                _reject()
            numbers.add(tuple(number))
            if len(numbers) > 64:
                _reject()
            values.append(dict(number=number, args=policy))
        groups.append(dict(selector=selector, paths=values))
    if cursor != len(tokens):
        _reject()
    return dict(features=features, handler=handler, selected=selected, groups=groups)


def _segments(buffer, frames):
    """Second pass, called only after *all* sensitive spans were erased."""
    result = []
    for kind, start, sectors, spans, key_size in frames:
        def text(index):
            begin, end = spans[index]
            return buffer[begin:end].decode('ascii')
        item = dict(kind=kind, start=start, sectors=sectors)
        if kind == 'linear':
            item.update(number=_number(text(0)), offset=_decimal(text(1)))
        elif kind == 'multipath':
            item.update(_multipath([text(index) for index in range(len(spans))]))
        else:
            cipher = text(0)
            if not re.fullmatch(r'[A-Za-z0-9_():,.-]{1,128}', cipher):
                _reject()
            options = []
            if len(spans) > 5:
                if _decimal(text(5)) != len(spans) - 6:
                    _reject()
                for index in range(6, len(spans)):
                    option = text(index)
                    if (option not in ('allow_discards', 'same_cpu_crypt',
                            'submit_from_crypt_cpus', 'no_read_workqueue',
                            'no_write_workqueue', 'iv_large_sectors') and
                            not re.fullmatch(r'sector_size:(512|1024|2048|4096)',
                                             option)):
                        _reject()
                    if option in options:
                        _reject()
                    options.append(option)
            item.update(cipher=cipher, key_size=key_size,
                        iv_offset=_decimal(text(2)),
                        number=_number(text(3)), offset=_decimal(text(4)),
                        options=options)
        if kind != 'multipath' and item['offset'] + sectors >= 1 << 64:
            _reject()
        result.append(item)
    return result


def active_table(dm_uuid, number):
    """One fixed-size ioctl; wipe controlled storage on every exit path.

    SECURE_DATA controls kernel storage, not userspace redaction. Only the
    mutable buffer is controlled here; no claim of process-wide zeroization.
    Native exceptions are deliberately replaced outside their except scope.
    """
    buffer = bytearray(_SIZE)
    fd = None
    result = None
    try:
        if (not isinstance(dm_uuid, str) or
                not re.fullmatch(r'[A-Za-z0-9_+.:-]{1,128}', dm_uuid) or
                type(number) not in (list, tuple) or len(number) != 2 or
                any(type(n) is not int or n < 0 for n in number) or
                number[0] >= 1 << 12 or number[1] >= 1 << 20):
            _reject()
        encoded = dm_uuid.encode('ascii')
        struct.pack_into('=3I3IiI', buffer, 0, 4, 45, 0, _SIZE, _START,
                         0, 0, _TABLE | _NOFLUSH | _SECURE)
        buffer[176:176 + len(encoded)] = encoded
        fd = os.open('/dev/mapper/control', os.O_RDONLY | os.O_CLOEXEC)
        fcntl.ioctl(fd, 0xc138fd0c, buffer, True)
        major, minor, patch, size, start, count, opened, flags = (
            struct.unpack_from('=3I3IiI', buffer))
        dev = struct.unpack_from('=Q', buffer, 40)[0]
        expected = (number[0] << 8 | (number[1] & 0xff) |
                    ((number[1] & ~0xff) << 12))
        # Kernel clears SECURE_DATA; refuse suspended/inactive/full/unknown.
        if (major != 4 or minor < 45 or start != _START or
                not _START + 41 <= size <= _SIZE or not 1 <= count <= 64 or
                dev != expected or flags & ~(_TABLE | _ACTIVE | _NOFLUSH | 1)
                or flags & (_TABLE | _ACTIVE | _NOFLUSH) !=
                    _TABLE | _ACTIVE | _NOFLUSH or
                any(buffer[176 + i] != value
                    for i, value in enumerate(encoded)) or
                buffer[176 + len(encoded)] != 0):
            _reject()
        frames = _framing(buffer, size, count)
        result = dict(version=1, uuid=dm_uuid, number=list(number),
                      event=struct.unpack_from('=I', buffer, 32)[0],
                      readonly=bool(flags & 1),
                      segments=_segments(buffer, frames))
    except Exception:
        result = None
    finally:
        _wipe(buffer)
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                result = None
    if result is None:
        raise exception.DeviceMutationUnsupported()
    return result
