# LUKS1 public header evidence source note

Root read the primary cryptsetup v2.7.0 sources via configured Tavily extraction
after web raw-cache misses. The extracted text escapes C markup, so it is not a
byte-exact source artifact or executable code. No native device/cryptsetup call.

- [luks.h](https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/lib/luks1/luks.h): LUKS1 magic, integer network byte order, widths and field order.
- [keymanage.c](https://raw.githubusercontent.com/mbroz/cryptsetup/v2.7.0/lib/luks1/keymanage.c): `_check_and_convert_hdr` checks magic and version1, hash support, conversions and keyslot/range constraints. `LUKS_read_phdr` with repair=0 also checks device capacity. Repair/write paths are not part of this task's header producer.

Offsets computed from those fixed field widths:

| Public region | Offset / length |
| --- | --- |
| Magic / BE version | 0 / 6, 6 / 2 |
| Cipher name / mode / hash specification | 8 / 32, 40 / 32, 72 / 32 |
| BE payload sector offset / key bytes | 104 / 4, 108 / 4 |
| Digest iteration count / UUID if needed | 164 / 4, 168 / 40 |
| Slot active / password iteration count, i=0..7 | 208+48*i / 8 |
| Slot key-material sector offset / stripe count | 248+48*i / 8 |

Skip master-key digest and digest salt at112..163 and every slot's salt region
216+48*i..247+48*i; no need to read key material. The first112 bytes contain only
public header prefix fields. They are not by themselves proof of complete
structural validity, successful decryption or the correct passphrase.

A selective fixed-range reader must bind all observations to the exact same
opened resource identity and capacity, reject short/failed reads and incompatible
version/cipher/key-size/ranges, and return typed public evidence only. Actual
accepted structural constraints must match the qualified native parser/backend;
do not guess padding/sizeof from the formatted extract or claim universal
cryptsetup/QEMU equivalence. Existing readonly helper/profile and stale-resource
checks remain in force. No raw header, key/digest/salt, or raw exception data in
RPC, journal or logs. Native parser/device qualification remains UNRUN.


## Released native reader profile: QEMU 8.2.0

This matches the project's existing source profile (libvirt10/QEMU8.2); it is
not installed-native qualification or a claim about all cryptsetup versions.

[QEMU private constants](https://raw.githubusercontent.com/qemu/qemu/v8.2.0/crypto/block-luks-priv.h):
version1; sector512; slot48; header592; slot-area4096; eight slots; stripes4000;
disabled0x0000DEAD; enabled0x00AC71F3. Creation minimum iterations1000 is NOT
the reader's lower bound.

[QEMU reader/validator](https://raw.githubusercontent.com/qemu/qemu/v8.2.0/crypto/block-luks.c),
functions splitkeylen309, check_header428, parse_header535, find_key946:

- Exact magic/version; cipher/mode/hash each NUL-terminated within32 bytes.
- Payload sector >=8; master iterations >0.
- Every slot: stripes4000; enabled/disabled constant only; enabled iterations>0.
- Length sectors = round_up(ceil(keyBytes*4000/512),8).
- All slot starts >=8; ends <=payload; pairwise half-open ranges disjoint.
- AES/Serpent/Twofish key sizes16/24/32 bytes; Cast5=16. XTS halves total key size
  before cipher lookup.
- Mode parses as mode-IV[:hash]. ESSIV needs hash; digest length selects same
  cipher-family size16/24/32; Cast5 ESSIV rejected. Plain/plain64 parse optional
  hash but ignore its effect.
- No enabled slot can produce a working password unlock. Structural validation
  alone does not verify the password.

[QAPI enums](https://raw.githubusercontent.com/qemu/qemu/v8.2.0/qapi/crypto.json):
hashes md5/sha1/sha224/sha256/sha384/sha512/ripemd160; modes ecb/cbc/xts/ctr;
IV plain/plain64/essiv. Membership is source-level syntax acceptance. Actual
crypto backend/build/FIPS availability remains a separate native gate. These
legacy-compatible names are not recommendations for new encryption policy.

Implementation safety constraints: preserve conditional comparison with non-null
Cinder cipher/key_size; never invent absent metadata. Bound key size before
arithmetic, reject odd XTS totals and overflow instead of reproducing C integer
truncation/wrap. Bind observed capacity and require every public range/payload
within the exact opened object; no detached-header/native format invention.
For native_new I/O require an enabled slot. Read selective public ranges only;
digest/salts/key material remain unread. Unknown read or changed resource refuses;
no header repair/format. Only typed evidence is published.

The root releases implementation using these concrete public structure rules.
Tests cover malformed/short/version2 headers, enabled/disabled slots, collisions,
range overlap/overflow/capacity, algorithm/key-size policy, and exclusion after
UNKNOWN. Actual password/decryption and installed native support remain UNRUN.

## Block capacity read: Linux 5.14 source

[block/ioctl.c](https://raw.githubusercontent.com/torvalds/linux/v5.14/block/ioctl.c)
handles native `BLKGETSIZE64` directly in `blkdev_ioctl` with
`return put_u64(argp, i_size_read(bdev->bd_inode));`. This case returns before
common/driver fallback and contains no mutating or write-mode-required leaf.
The compat handler has a different command number but also returns a u64 size.

The author independently checked `include/uapi/linux/fs.h` and
`include/uapi/asm-generic/ioctl.h`: `_IOR(0x12,114,size_t)` gives 0x80081272 for
the qualified x86_64 ABI. Use exactly eight output bytes, reject failed/short
output and unsupported ABI, and bind the read to the same FD identity before
and after the selective public reads. Cross-check ordinary SCSI graph sectors
independently. This is read-only source evidence, not an executed ioctl or a
claim of universal architecture compatibility. No block device was opened.
