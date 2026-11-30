/* SPDX-License-Identifier: Apache-2.0
 * NVFWP001: fixed root-supervisor pipe ABI, never setuid or socket exposed.
 * Linux >= 6.8 UAPI required; no fallback syscalls or permission emulation.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <inttypes.h>
#include <linux/capability.h>
#include <linux/magic.h>
#include <linux/mount.h>
#include <linux/openat2.h>
#include <linux/stat.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/fsuid.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#if !defined(SYS_openat2) || !defined(SYS_faccessat2) || \
    !defined(SYS_statmount) || !defined(STATX_MNT_ID_UNIQUE)
#error "Requires Linux 6.8+ headers and exact native syscall ABI"
#endif

static void fail(unsigned check)
{
    /* Fixed check and errno only: never echo a path or secret bytes. */
    fprintf(stderr, "probe:%u:%d\n", check, errno);
    exit(check);
}

static void read_exact(void *ptr, size_t length)
{
    size_t done = 0;
    while (done < length) {
        ssize_t got = read(STDIN_FILENO, (char *)ptr + done, length - done);
        if (got <= 0) fail(10);
        done += (size_t)got;
    }
}

static uint32_t word(void)
{
    uint32_t v;
    read_exact(&v, sizeof(v));
    return ntohl(v);
}

static struct statmount mount_of(struct statx *sx)
{
    struct mnt_id_req req = {
        .size = sizeof(req), .mnt_id = sx->stx_mnt_id,
        .param = STATMOUNT_MNT_BASIC | STATMOUNT_SB_BASIC
    };
    struct statmount sm = {0};
    if (syscall(SYS_statmount, &req, &sm, sizeof(sm), 0) < 0) fail(23);
    if ((sm.mask & req.param) != req.param ||
        sm.mnt_id != sx->stx_mnt_id || (sm.mnt_attr & MOUNT_ATTR_IDMAP))
        fail(24);
    return sm;
}

static struct statx identity(int fd)
{
    struct statx sx = {0};
    unsigned mask = STATX_BASIC_STATS | STATX_MNT_ID_UNIQUE;
    if (syscall(SYS_statx, fd, "", AT_EMPTY_PATH | AT_SYMLINK_NOFOLLOW,
                mask, &sx) < 0 || (sx.stx_mask & mask) != mask) fail(22);
    return sx;
}

static int resolve(const char *path)
{
    struct open_how how = {
        .flags = O_PATH | O_CLOEXEC,
        .resolve = RESOLVE_NO_SYMLINKS | RESOLVE_NO_MAGICLINKS
    };
    int fd = (int)syscall(SYS_openat2, AT_FDCWD, path, &how, sizeof(how));
    if (fd < 0) fail(21);
    return fd;
}

static void ancestors(char *path)
{
    /* Resolve every ancestor from root under actual prospective credentials.
     * No inherited root-opened directory fd is used for target lookup. */
    for (char *p = path + 1; *p; ++p) {
        if (*p != '/') continue;
        *p = 0;
        int fd = resolve(path);
        struct statx sx = identity(fd);
        if (!S_ISDIR(sx.stx_mode)) fail(25);
        (void)mount_of(&sx);
        close(fd);
        *p = '/';
    }
    int fd = resolve("/");
    struct statx sx = identity(fd);
    (void)mount_of(&sx);
    close(fd);
}

int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 1 || getuid() != 0 || geteuid() != 0) fail(11);
    alarm(2);
    /* The Python supervisor closes all non-stdio descriptors before exec. */
    if (syscall(SYS_close_range, 3U, ~0U, 0U) < 0) fail(12);
    char magic[8];
    read_exact(magic, sizeof(magic));
    if (memcmp(magic, "NVFWP001", 8)) fail(13);
    uid_t uid = word();
    gid_t gid = word();
    unsigned count = word(), roles = word();
    if (!uid || uid == (uid_t)-1 || !gid || gid == (gid_t)-1 ||
        !count || count > 256 || !roles || roles > 3) fail(14);
    gid_t groups[256], actual[256];
    int has_gid = 0;
    for (unsigned i = 0; i < count; ++i) {
        groups[i] = word();
        if (groups[i] == (gid_t)-1 || (i && groups[i] <= groups[i-1])) fail(14);
        has_gid |= groups[i] == gid;
    }
    if (!has_gid) fail(14);
    if (prctl(PR_SET_KEEPCAPS, 0L, 0L, 0L, 0L) < 0 ||
        prctl(PR_CAP_AMBIENT, PR_CAP_AMBIENT_CLEAR_ALL, 0L, 0L, 0L) < 0 ||
        setgroups(count, groups) < 0 || setresgid(gid, gid, gid) < 0 ||
        setresuid(uid, uid, uid) < 0) fail(15);
    struct __user_cap_header_struct ch = {_LINUX_CAPABILITY_VERSION_3, 0};
    struct __user_cap_data_struct cd[2] = {{0}, {0}};
    if (syscall(SYS_capset, &ch, cd) < 0 ||
        syscall(SYS_capget, &ch, cd) < 0) fail(16);
    uid_t ru, eu, su;
    gid_t rg, eg, sg;
    if (getresuid(&ru, &eu, &su) < 0 || getresgid(&rg, &eg, &sg) < 0 ||
        ru != uid || eu != uid || su != uid || rg != gid || eg != gid ||
        sg != gid || (uid_t)setfsuid((uid_t)-1) != uid ||
        (gid_t)setfsgid((gid_t)-1) != gid ||
        getgroups(256, actual) != (int)count ||
        memcmp(groups, actual, count * sizeof(gid_t)) ||
        cd[0].effective || cd[0].permitted || cd[0].inheritable ||
        cd[1].effective || cd[1].permitted || cd[1].inheritable ||
        prctl(PR_GET_SECCOMP, 0L, 0L, 0L, 0L) != 0) fail(17);
    /* No capability survives. Dropping optional SYS_RAWIO is equivalent for
     * the admitted regular-file permission checks; no device access occurs. */
    printf("{\"version\":1,\"uid\":%u,\"gid\":%u,\"groups\":[", uid, gid);
    for (unsigned i = 0; i < count; ++i)
        printf("%s%u", i ? "," : "", groups[i]);
    printf("],\"resources\":[");
    const char *names[] = {"loader", "template", "nvram"};
    unsigned seen = 0;
    for (unsigned i = 0; i < roles; ++i) {
        unsigned role = word(), length = word();
        char path[4096];
        if (role > 2 || (seen & (1U << role)) || !length || length > 4095)
            fail(18);
        seen |= 1U << role;
        read_exact(path, length);
        path[length] = 0;
        if (path[0] != '/' || strlen(path) != length || strstr(path, "//") ||
            strstr(path, "/../") || strstr(path, "/./") ||
            path[length - 1] == '/') fail(18);
        ancestors(path);
        int fd = resolve(path);
        struct statx sx = identity(fd);
        struct statmount sm = mount_of(&sx);
        if (!S_ISREG(sx.stx_mode) ||
            (sm.sb_magic != EXT4_SUPER_MAGIC && sm.sb_magic != XFS_SUPER_MAGIC))
            fail(26);
        int access = R_OK | (role == 2 ? W_OK : 0);
        if (syscall(SYS_faccessat2, fd, "", access,
                    AT_EMPTY_PATH | AT_EACCESS) < 0) fail(27);
        if (role == 2 && (!sx.stx_size || sx.stx_uid != uid || sx.stx_gid != gid ||
            (sx.stx_attributes_mask & (STATX_ATTR_IMMUTABLE | STATX_ATTR_APPEND))
             != (STATX_ATTR_IMMUTABLE | STATX_ATTR_APPEND) ||
            sx.stx_attributes & (STATX_ATTR_IMMUTABLE | STATX_ATTR_APPEND |
                                STATX_ATTR_COMPRESSED | STATX_ATTR_ENCRYPTED) ||
            sm.mnt_attr & MOUNT_ATTR_RDONLY || sm.sb_flags & MS_RDONLY)) fail(28);
        struct statx after = identity(fd);
        if ((role == 2 && !after.stx_size) || sx.stx_ino != after.stx_ino || sx.stx_mnt_id != after.stx_mnt_id ||
            sx.stx_uid != after.stx_uid || sx.stx_gid != after.stx_gid ||
            sx.stx_mode != after.stx_mode || sx.stx_attributes != after.stx_attributes ||
            sx.stx_attributes_mask != after.stx_attributes_mask ||
            (role != 2 && (sx.stx_size != after.stx_size ||
                memcmp(&sx.stx_mtime, &after.stx_mtime, sizeof(sx.stx_mtime)) ||
                memcmp(&sx.stx_ctime, &after.stx_ctime, sizeof(sx.stx_ctime))))) fail(29);
        printf("%s{\"role\":\"%s\",\"dev_major\":%u,\"dev_minor\":%u,"
               "\"ino\":%" PRIu64 ",\"mount_id\":%" PRIu64 ","
               "\"mount_id_old\":%u,\"mount_flags\":%" PRIu64 ",\"uid\":%u,\"gid\":%u,"
               "\"mode\":%u,\"size\":%" PRIu64 ","
               "\"attributes\":%" PRIu64 ",\"attributes_mask\":%" PRIu64 "}",
               i ? "," : "", names[role], sx.stx_dev_major, sx.stx_dev_minor,
               (uint64_t)sx.stx_ino, (uint64_t)sx.stx_mnt_id,
               sm.mnt_id_old, (uint64_t)sm.mnt_attr, sx.stx_uid, sx.stx_gid, sx.stx_mode,
               (uint64_t)sx.stx_size, (uint64_t)sx.stx_attributes,
               (uint64_t)sx.stx_attributes_mask);
        close(fd);
    }
    char extra;
    if (read(STDIN_FILENO, &extra, 1) != 0) fail(19);
    puts("]}");
    return fflush(stdout) ? 30 : 0;
}
