# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy at http://www.apache.org/licenses/LICENSE-2.0


"""Fixed installed dependency contract shared by storage and SCSI helpers."""
from importlib import metadata

from nova import exception


DEPENDENCIES = {'os-brick': '6.11.1', 'keystoneauth1': '5.10.0',
                'oslo.concurrency': '7.1.0', 'python-cinderclient': '9.7.0'}


def qualify_dependencies():
    try:
        versions = {name: metadata.version(name) for name in DEPENDENCIES}
    except metadata.PackageNotFoundError:
        raise exception.DeviceMutationUnsupported()
    if versions != DEPENDENCIES:
        raise exception.DeviceMutationUnsupported()
