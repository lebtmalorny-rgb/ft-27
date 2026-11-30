# Fixed connector companion source provenance

Isolated source only; no install, deployment or upstream publication.

Checkout: `/Users/dmitry/Desktop/cinder/work/os-brick-lun-connector`.
Upstream: `https://github.com/openstack/os-brick.git`.
Tag: `6.11.1`; tag object `2b82cb76f3e90a3ac19bbd3d83b230067ec9ff18`.
BASE commit: `eb1854e64363ebf9f6e435b3702182c693b7bf5a`.
Installed package metadata: os-brick6.11.1. Reached baseline byte comparisons:

- `os_brick/privileged/__init__.py`: SHA256 `674f12d81c84667dd5edfee2f2d4feaa571e6675eabe279601f21344d28b9a56`; installed bytes equal.
- `os_brick/privileged/rootwrap.py`: SHA256 `eec9a9998bb7aefc40e9bb891f570e54deaaca3219cc3b51028f6c7baf6182b5`; installed bytes equal.
- `os_brick/privileged/nvmeof.py`: SHA256 `ad00faedc80f3ea36f3ccaedfb835950caabc4a47db0dd073b99663cf87d8fe4`; installed bytes equal.
- `os_brick/initiator/connector.py`: SHA256 `86ce8f5f1bd4ff9cba6a0e4a3afd82d5d9b57f28a81f46d7b3125dbabaad60fe`; installed bytes equal.
- `os_brick/initiator/connectors/nvmeof.py`: SHA256 `b00c9370cc5c1116d6799a492c4f0d62c21254d445ff33ea42b5ad892c1ce2ea`; installed bytes equal.
- `os_brick/initiator/connectors/lightos.py`: SHA256 `a9943a5ba13ce08ef8d2e0158280f5d774bd0c162e0f55713a3ccb2c1e24f8e0`; installed bytes equal.
- `os_brick/initiator/connectors/iscsi.py`: SHA256 `df8c4ddeae6a4af89a2a1064d1b9ea572cbe1fb729bb5159b116a5fc5137f9d8`; installed bytes equal.
- `os_brick/initiator/connectors/fibre_channel.py`: SHA256 `4effea20b90c3f4de0de86739388a9c880db80dc18c3ffc71a92c1ef93c1f80f`; installed bytes equal.
- `os_brick/initiator/linuxfc.py`: SHA256 `53095dbbda7da901bcddf7378ec0bb1775f8c1a0fd2f7a25daa5e48b8b204e06`; installed bytes equal.
- `os_brick/utils.py`: SHA256 `ab72e59eb0641d1f8e67985512db92d15701a9312cabcf69a1b834567be0c46a`; installed bytes equal.

Source downloaded with shallow clone at the exact tag; detached isolated checkout. No AGENTS.md found in companion source. No source changes or test/native execution there at this checkpoint. Eventual ordered companion patch/tests/checksums remain part of the final atomic bundle, not a separate push.
