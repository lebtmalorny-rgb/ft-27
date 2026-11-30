# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0
"""Fixed actual-owner NVMe version producer; no generic execution RPC.

Source implementation preserves retained provenance and normal exec semantics.
Target ELF/loader/runtime/Eventlet/LSM acceptance remains explicitly unverified;
no stdout, DTO or caller readiness flag substitutes for that qualification.
"""
from nova.virt.libvirt import ordinary_connector_process


def nvme_version(owned):
    return ordinary_connector_process.execute(owned)
