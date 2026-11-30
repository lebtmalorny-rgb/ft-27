# Task5e1d2 PMEM finite observation source evidence

Read primary Linux v5.14 and ndctl v71 source through configured Tavily extraction.
No native ndctl, DAX open/mmap, host mutation or package installation. Formatted
extraction is not byte-exact C (some Markdown escapes/operators are transformed),
so references below are functions, not claimed original line numbers or hashes.

## Linux DAX mapping ABI

https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/dax/bus.c

- dev_dax_size sums range_len over every range. size_show returns this decimal;
  align_show returns dev_dax->align decimal.
- start_show/end_show return range start/inclusive end as hexadecimal; pgoff_show
  exposes page_offset as hexadecimal. Each is a mapping child read-only attribute.
- devm_register_dax_mapping creates child mapping%d under dev_dax. Mapping id
  allocation is distinct from range_id: do not assume contiguous ids.
- alloc_dev_dax_range sets pgoff to summed PHYS_PFN lengths of prior ranges.
  Source documents ranges ordered by increasing pgoff; physical ranges need not
  be contiguous. resource_show exposes only the first range start, not all ranges.
- dax_region exposes id/size/align. Static region hides mutating allocation attrs.

https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/dax/device.c

Actual mmap translation selects a range by its pgoff interval and computes
PFN_PHYS(pgoff-range.pgoff)+range.start, with size bounded by range.end. Observation
must preserve every range, exact page size and page offsets, total size, alignment
and device identity. No mmap/probe is performed by our source inspection.

## ndctl JSON versus raw namespace identity

https://raw.githubusercontent.com/pmem/ndctl/v71/ndctl/list.c
https://raw.githubusercontent.com/pmem/ndctl/v71/util/json.c

-X enables UTIL_JSON_DAX and DAX_DEVS, not DAX_MAPPINGS. With no other list flags,
it selects devdax namespaces. Default listing excludes inactive namespaces.
util_namespace_to_json for devdax emits uuid from ndctl_dax_get_uuid: this is the
DAX personality UUID, NOT raw namespace UUID. raw_uuid requires verbose output.
Namespace dev/mode/size/map and daxregion id/size/align/devices are projected;
device chardev/size/align/mode identify the DAX device. Mapping arrays require a
separate flag and cannot be assumed present in current `ndctl list -X` output.

https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/nvdimm/namespace_devs.c

uuid_show exposes raw namespace UUID; size_show namespace capacity; resource_show
namespace physical base. holder_show is TEXT containing claim device name, not a
symlink. Missing UUID/size is not a valid retained binding.

https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/nvdimm/pfn_devs.c

DAX/PFN personality uuid is nd_pfn->uuid; namespace_show identifies its namespace.
Enabled resource = namespace.res.start + start_pad + pfn_sb.dataoff; enabled size
subtracts start_pad/end_trunc/dataoff from namespace resource size. Disabled
resource/size observation errors. Thus seal both raw namespace and personality
UUIDs plus base/capacity/data-resource/data-size and derived data offset; do not
invent historical UUID from a Resource which never stored it.

https://raw.githubusercontent.com/pmem/ndctl/v71/daxctl/lib/libdaxctl.c

Mapping reader consumes mapping%d/start,end,page_offset via base-0 integer
parsing. Library getters return cached resource/size/align, so fresh sysfs reads
are required rather than claiming driver cache as current identity.

## Proposed finite retained observer

Fresh bounded ndctl list -X public projection plus fresh sysfs namespace/personality
and dev_dax mapping attributes, exact char-node stat + /sys/dev/char linkage.
Enumerate bounded mapping[0-9]+ children without contiguous-id assumption; require
pgoff starts0, ordered contiguous logical coverage, disjoint physical ranges,
size sum and alignment compatibility. Read snapshots twice and re-stat/link
identity; no DAX content reads/writes. Parent/sysfs driver linkage still needs its
exact source path qualified before implementation (attempted drivers/dax/pmem.c
was404; likely pmem/core.c). All runtime/native ABI qualification remains UNRUN.

Forward binding uses protected Resource provider/class/identifier/metadata,
ComputeNode and current exclusion; legacy earlier same-name replacement cannot
be detected without historical identity. Both start and HARD preserve content.

## Parent/static range follow-up recovered

https://raw.githubusercontent.com/torvalds/linux/v5.14/drivers/dax/pmem/core.c

__dax_pmem_probe receives the nd_dax personality device; obtains namespace through
nvdimm_namespace_common_probe; nvdimm_setup_pfn provides pgmap.range, then adds
pfn_sb.dataoff to range.start. alloc_dax_region gets this personality as parent,
namespace-derived region/id, exact alignment, IORESOURCE_DAX_STATIC; dev_dax_data
uses that region, namespace id and range_len. No observation calls these probe
functions; they establish the sysfs relationship already created by the driver.

bus.c devm_create_dev_dax names dax<region>.<id>, sets dev->devt from dax inode
rdev, dev->parent to region parent (the personality), bus dax for DEV_DAX_BUS or
legacy dax class otherwise. Thus the observer must accept source-qualified bus
or class topology only with exact /sys/dev/char linkage, personality parent and
namespace association; it must not infer parent identity from name alone.
The missing core source issue above is resolved; actual host ABI remains UNRUN.

## Concrete observer source follow-up after350

Fresh primary extracts: Linux5.14 drivers/base/core.c device_add_class_symlinks
creates class `subsystem` and exact `device` symlink to dev->parent; device_create_sys_dev_entry
creates exact /sys/dev/char dev_t link. ndctl71 util/json.c namespace `name` is
ndctl_namespace_get_alt_name, distinct from `dev`; static dax region/device size
and alignment project separately. ndctl/ndctl.c cmd_version prints VERSION plus
newline. Fixed --version/list -X only, via existing bounded one-shot child
transport; fake process tests only. Shared ordinary_binary helper preserves
existing cryptsetup binary observation verbatim and adds finite ndctl selector;
no caller-selected executable or new general launcher. Include both new modules
in final source/compiled inventory. No native binary/profile qualification here.
