/* Saves, settings and VitaForge's messages for a drafted Vita build. SPDX-License-Identifier: MIT
 *
 * app0:, where a Vita game starts, is read-only. A game written for a PC often writes next to its own files,
 * so the draft links with -Wl,--wrap for the C and POSIX file calls. That reaches the game, SDL and the C++
 * library without changing any of them.
 *
 *   A file written next to the game goes to <own folder>/saved/<the same path>.
 *   A read looks there first, then at the packaged file.
 *   A packaged folder that the draft put under data/ is also found by the name it has in the game's source.
 *   A packaged file that is deleted or renamed is noted in <own folder>/removed/.
 *
 * A save replaced by renaming over it is set aside first: see "replacing a saved file".
 *
 * Only paths that are relative, or start with app0:, are redirected. A full path to another drive is the
 * game's own choice and is passed through, as are the Vita's sce calls.
 */
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "vitaforge_files.h"

#ifndef VFD_PACKAGE_ROOT
#define VFD_PACKAGE_ROOT "app0:"
#endif
#ifndef VFD_OWN_ROOT
#error "VFD_OWN_ROOT, the draft's own folder, is set by its CMakeLists.txt"
#endif
/* On the Vita a path such as /save.dat is on the current folder's drive, so from app0: it is the game's own. */
#ifndef VFD_SLASH_IS_PACKAGE
#define VFD_SLASH_IS_PACKAGE (VFD_PACKAGE_ROOT[sizeof VFD_PACKAGE_ROOT - 2] == ':')
#endif
#define SAVED_ROOT VFD_OWN_ROOT "/saved"
#define REMOVED_ROOT VFD_OWN_ROOT "/removed"
#define NEW_SUFFIX "#vfd-new"
#define OLD_SUFFIX "#vfd-old"
#define VFD_PATH 1024

FILE *__real_fopen(const char *path, const char *mode);
FILE *__real_freopen(const char *path, const char *mode, FILE *stream);
int __real_open(const char *path, int flags, ...);
int __real_stat(const char *path, struct stat *status);
int __real_lstat(const char *path, struct stat *status);
int __real_access(const char *path, int mode);
int __real_mkdir(const char *path, mode_t mode);
int __real_rmdir(const char *path);
int __real_remove(const char *path);
int __real_unlink(const char *path);
int __real_rename(const char *from, const char *to);
int __real_truncate(const char *path, off_t length);
int __real_chdir(const char *path);
char *__real_getcwd(char *buffer, size_t size);
DIR *__real_opendir(const char *path);
struct dirent *__real_readdir(DIR *folder);
int __real_readdir_r(DIR *folder, struct dirent *entry, struct dirent **result);
int __real_closedir(DIR *folder);
void __real_rewinddir(DIR *folder);
void __real_seekdir(DIR *folder, long position);
long __real_telldir(DIR *folder);
int __real_dirfd(DIR *folder);

/* Pairs of names, ended by NULL: a folder in the game's source, and where the package has it when that is not
 * data/<the same name>. A draft that needs any brings its own list in vitaforge_packaged.c. */
__attribute__((weak)) const char *const vfd_packaged[] = {NULL};

/* ---- where a path points ---- */

enum { OUTSIDE, INSIDE, CLIMBED, TOO_LONG };

struct spot {
    int kind;
    char rel[VFD_PATH];     /* the path inside the game's folder, "" for the folder itself */
    const char *source;     /* what to hand the real call to reach the packaged file */
    char built[VFD_PATH];
};

/* What follows root in path, or NULL when path is not under it. */
static const char *under(const char *path, const char *root) {
    const char *colon = strchr(root, ':');
    if (colon) { /* drive names ignore case, and may or may not be followed by a slash */
        size_t drive = (size_t)(colon - root) + 1;
        if (strncasecmp(path, root, drive)) return NULL;
        path += drive;
        root += drive;
        while (*path == '/') path++;
        while (*root == '/') root++;
    }
    size_t length = strlen(root);
    if (length && (colon ? strncasecmp(path, root, length) : strncmp(path, root, length))) return NULL;
    path += length;
    if (length && *path && *path != '/') return NULL;
    while (*path == '/') path++;
    return path;
}

static int names_a_drive(const char *path) {
    const char *end = path;
    while (isalnum((unsigned char)*end)) end++;
    return *end == ':';
}

static int join(char *out, const char *root, const char *rel) {
    const char *slash = !*rel || (*root && root[strlen(root) - 1] == ':') ? "" : "/";
    if (snprintf(out, VFD_PATH, "%s%s%s", root, slash, rel) < VFD_PATH) return 0;
    errno = ENAMETOOLONG;
    return -1;
}

/* Adds path to rel, following "." and "..". */
static int follow(struct spot *spot, const char *path) {
    size_t used = strlen(spot->rel);
    while (*path) {
        size_t length = strcspn(path, "/");
        if (length == 2 && !memcmp(path, "..", 2)) {
            if (!used) spot->kind = CLIMBED;
            while (used && spot->rel[used - 1] != '/') used--;
            if (used) used--;
        } else if (length && !(length == 1 && *path == '.')) {
            if (used + length + 2 > sizeof spot->rel) return -1;
            if (used) spot->rel[used++] = '/';
            memcpy(spot->rel + used, path, length);
            used += length;
        }
        spot->rel[used] = 0;
        path += length;
        while (*path == '/') path++;
    }
    return 0;
}

/* Where the package has rel, when it is not at that path itself. A PC game opens gfx/a.png beside its program;
 * the draft packages that folder as data/gfx. */
static int packaged_elsewhere(char *out, const char *rel, struct stat *status) {
    char moved[VFD_PATH];
    for (const char *const *pair = vfd_packaged; *pair; pair += 2) {
        const char *rest = under(rel, pair[0]);
        if (rest && !join(moved, pair[1], rest) && !join(out, VFD_PACKAGE_ROOT, moved) && !__real_stat(out, status))
            return 1;
    }
    return !join(moved, "data", rel) && !join(out, VFD_PACKAGE_ROOT, moved) && !__real_stat(out, status);
}

static void locate(const char *path, struct spot *spot) {
    spot->kind = OUTSIDE;
    spot->rel[0] = 0;
    spot->source = path;
    if (!path || !*path) return;
    const char *base = "", *rest = under(path, "app0:");
    char now[VFD_PATH];
    int moved = 0;
    if (!rest) rest = under(path, VFD_PACKAGE_ROOT);
    if (!rest) {
        if (names_a_drive(path) || (*path == '/' && !VFD_SLASH_IS_PACKAGE)) return;
        if (!__real_getcwd(now, sizeof now)) return;
        const char *folder = under(now, SAVED_ROOT);
        if (folder) moved = 1;
        else if (!(folder = under(now, "app0:")) && !(folder = under(now, VFD_PACKAGE_ROOT))) return;
        if (*path == '/') { /* a real call would not know this folder stands for the drive */
            rest = path;
            moved = 1;
        } else {
            rest = path;
            base = folder;
        }
    }
    spot->kind = INSIDE;
    if (follow(spot, base) || follow(spot, rest)) {
        spot->kind = TOO_LONG;
        errno = ENAMETOOLONG;
    } else if (moved) { /* the given path does not lead to the packaged file, so use its full path */
        if (join(spot->built, VFD_PACKAGE_ROOT, spot->rel)) spot->kind = TOO_LONG;
        else spot->source = spot->built;
    }
    if (spot->kind == INSIDE && *spot->rel) {
        char other[VFD_PATH];
        struct stat status;
        int reason = errno;
        if (__real_stat(spot->source, &status) && packaged_elsewhere(other, spot->rel, &status)) {
            memcpy(spot->built, other, sizeof other);
            spot->source = spot->built;
        }
        errno = reason;
    }
}

/* ---- the saved and packaged views of one path ---- */

/* Makes the folders above path, from the draft's own folder down. */
static void make_parents(const char *path) {
    char folder[VFD_PATH];
    struct stat status;
    size_t start = strlen(VFD_OWN_ROOT), length = strlen(path);
    if (length >= sizeof folder) return;
    memcpy(folder, path, length + 1);
    char *last = strrchr(folder, '/');
    if (last) { /* usually there already, and a game may write one file very often */
        *last = 0;
        int there = !__real_stat(folder, &status);
        *last = '/';
        if (there) return;
    }
    for (size_t i = start; i < length; i++) {
        if (folder[i] != '/') continue;
        folder[i] = 0;
        __real_mkdir(folder, 0777);
        folder[i] = '/';
    }
}

static int marker(char *out, const char *rel) {
    if (snprintf(out, VFD_PATH, "%s/%s#gone", REMOVED_ROOT, rel) < VFD_PATH) return 0;
    errno = ENAMETOOLONG;
    return -1;
}

/* Whether anything has ever been deleted: asked once, since only this program adds the folder. */
static int any_removed = -1;

static int has_removals(void) {
    struct stat status;
    if (any_removed < 0) any_removed = !__real_stat(REMOVED_ROOT, &status);
    return any_removed;
}

/* Has the game deleted this packaged path, or a folder above it? */
static int gone(const char *rel) {
    char path[VFD_PATH], part[VFD_PATH];
    struct stat status;
    if (!has_removals()) return 0;
    size_t length = strlen(rel);
    for (size_t i = 1; i <= length; i++) {
        if (rel[i] && rel[i] != '/') continue;
        memcpy(part, rel, i);
        part[i] = 0;
        if (!marker(path, part) && !__real_stat(path, &status)) return 1;
    }
    return 0;
}

/* Notes that the packaged path is deleted. *added says whether this call wrote the note. */
static int mark_gone(const char *rel, int *added) {
    char path[VFD_PATH];
    struct stat status;
    *added = 0;
    if (marker(path, rel)) return -1;
    if (!__real_stat(path, &status)) return 0;
    make_parents(path);
    FILE *file = __real_fopen(path, "w");
    if (!file) return -1;
    if (fclose(file)) {
        int reason = errno;
        __real_unlink(path);
        errno = reason;
        return -1;
    }
    any_removed = *added = 1;
    return 0;
}

/* Leaves errno as it was: this runs after the call whose result the game is about to see. */
static void clear_gone(const char *rel) {
    char path[VFD_PATH];
    int reason = errno;
    if (has_removals() && !marker(path, rel)) __real_unlink(path);
    errno = reason;
}

/* ---- replacing a saved file ---- */

/* VitaSDK's rename removes an existing target before it moves the source, so a stop in between loses the old
 * file. A save is therefore set aside as name#vfd-old until the new one is in place, and put back by the next
 * lookup if the program stopped first. Only files in the draft's own folder are treated this way. */

static int with_suffix(char *out, const char *path, const char *suffix) {
    if (snprintf(out, VFD_PATH, "%s%s", path, suffix) < VFD_PATH) return 0;
    errno = ENAMETOOLONG;
    return -1;
}

/* Held while a file is away from its own name, so that another thread does not put it back half way. */
static char replacing;

static void hold(void) {
    while (__atomic_test_and_set(&replacing, __ATOMIC_ACQUIRE)) usleep(1000);
}

static void release(void) { __atomic_clear(&replacing, __ATOMIC_RELEASE); }

static void restore(const char *saved) {
    char old[VFD_PATH];
    struct stat status;
    if (with_suffix(old, saved, OLD_SUFFIX) || __real_stat(old, &status)) return;
    hold();
    if (__real_stat(saved, &status)) __real_rename(old, saved);
    release();
}

/* A stat of a saved path, after putting back a file that a stopped replacement left set aside. */
static int saved_stat(const char *saved, struct stat *status, int (*real)(const char *, struct stat *)) {
    if (!real(saved, status)) return 0;
    restore(saved);
    return real(saved, status);
}

/* Before a saved file is deleted or moved away, so that nothing of it can come back. */
static void drop_leftovers(const char *saved) {
    char leftover[VFD_PATH];
    if (!with_suffix(leftover, saved, OLD_SUFFIX)) __real_unlink(leftover);
    if (!with_suffix(leftover, saved, NEW_SUFFIX)) __real_unlink(leftover);
}

/* Puts source where target, a path in the draft's own folder, is. */
static int put_in_place(const char *source, const char *target) {
    char old[VFD_PATH];
    struct stat status;
    if (__real_stat(target, &status) || !S_ISREG(status.st_mode)) return __real_rename(source, target);
    if (with_suffix(old, target, OLD_SUFFIX)) return -1;
    hold();
    __real_unlink(old);
    int failed = __real_rename(target, old);
    if (!failed) {
        failed = __real_rename(source, target);
        if (failed) {
            int reason = errno;
            __real_rename(old, target);
            errno = reason;
        } else {
            __real_unlink(old);
        }
    }
    release();
    return failed;
}

/* Names that differ only in case are one file on the Vita, so renaming one to the other would remove the file
 * it is about to move. It goes by way of another name. */
static int change_case(const char *source, const char *target) {
    char aside[VFD_PATH];
    if (with_suffix(aside, target, OLD_SUFFIX)) return -1;
    hold();
    int failed = __real_rename(source, aside);
    if (!failed) {
        failed = __real_rename(aside, target);
        if (failed) {
            int reason = errno;
            __real_rename(aside, source);
            errno = reason;
        }
    }
    release();
    return failed;
}

static int in_package(const char *rel, struct stat *status) {
    char path[VFD_PATH];
    return (!join(path, VFD_PACKAGE_ROOT, rel) && !__real_stat(path, status)) || packaged_elsewhere(path, rel, status);
}

enum { NOWHERE, IN_SAVED, IN_PACKAGE };

static int look(const char *rel, struct stat *status) {
    char path[VFD_PATH];
    if (!*rel) {
        memset(status, 0, sizeof *status);
        status->st_mode = S_IFDIR | 0777;
        return IN_PACKAGE;
    }
    if (!join(path, SAVED_ROOT, rel) && !saved_stat(path, status, __real_stat)) return IN_SAVED;
    if (!gone(rel) && in_package(rel, status)) return IN_PACKAGE;
    return NOWHERE;
}

/* A new file or folder needs the folder above it, as it would anywhere. */
static int has_parent(const char *rel) {
    char parent[VFD_PATH];
    struct stat status;
    const char *slash = strrchr(rel, '/');
    if (!slash) return 1;
    memcpy(parent, rel, (size_t)(slash - rel));
    parent[slash - rel] = 0;
    if (look(parent, &status) == NOWHERE) errno = ENOENT;
    else if (!S_ISDIR(status.st_mode)) errno = ENOTDIR;
    else return 1;
    return 0;
}

/* own says that `to` is in the draft's own folder, not a full path the game chose. */
static int copy_file(const char *from, const char *to, int own) {
    char part[VFD_PATH];
    if (with_suffix(part, to, NEW_SUFFIX)) return -1;
    FILE *in = __real_fopen(from, "rb");
    if (!in) return -1;
    FILE *out = __real_fopen(part, "wb");
    char *buffer = out ? malloc(16384) : NULL;
    int ok = buffer != NULL;
    for (size_t length; ok && (length = fread(buffer, 1, 16384, in)) > 0;) ok = fwrite(buffer, 1, length, out) == length;
    if (ok && ferror(in)) ok = 0;
    free(buffer);
    fclose(in);
    if (out && fclose(out)) ok = 0;
    if (ok && !(own ? put_in_place(part, to) : __real_rename(part, to))) return 0;
    __real_unlink(part);
    errno = EIO;
    return -1;
}

/* Gets the saved copy of a file ready to be written, and gives its path. */
static int prepare_write(const struct spot *spot, int create, int truncate, int exclusive, char *saved) {
    struct stat status;
    if (spot->kind != INSIDE) {
        if (spot->kind == CLIMBED) errno = EACCES;
        return -1;
    }
    if (!*spot->rel) {
        errno = EISDIR;
        return -1;
    }
    if (!has_parent(spot->rel) || join(saved, SAVED_ROOT, spot->rel)) return -1;
    int where = look(spot->rel, &status);
    if (where != NOWHERE && exclusive) errno = EEXIST;
    else if (where != NOWHERE && S_ISDIR(status.st_mode)) errno = EISDIR;
    else if (where == NOWHERE && !create) errno = ENOENT;
    else {
        make_parents(saved);
        if (where == IN_PACKAGE && !truncate && copy_file(spot->source, saved, 1)) return -1;
        return 0; /* the caller clears any note once its open has worked: a failed one leaves the file deleted */
    }
    return -1;
}

/* The saved copy of a file to read, the given path, or NULL when the game has deleted it. */
static const char *to_read(const struct spot *spot, char *saved) {
    struct stat status;
    if (spot->kind == TOO_LONG) return NULL;
    if (spot->kind != INSIDE || !*spot->rel) return spot->source;
    if (!join(saved, SAVED_ROOT, spot->rel) && !saved_stat(saved, &status, __real_stat)) {
        /* A saved folder does not hide the packaged one: opendir opens it through here. */
        return S_ISREG(status.st_mode) ? saved : spot->source;
    }
    if (gone(spot->rel)) {
        errno = ENOENT;
        return NULL;
    }
    return spot->source;
}

/* ---- the wrapped calls ---- */

static const char *for_stream(const char *path, const char *mode, struct spot *spot, char *saved) {
    locate(path, spot);
    if (spot->kind == OUTSIDE) return path;
    if (!strpbrk(mode, "wa+")) return to_read(spot, saved);
    return prepare_write(spot, mode[0] != 'r', mode[0] == 'w', strchr(mode, 'x') != NULL, saved) ? NULL : saved;
}

/* A deleted name that has been opened for writing is no longer deleted. */
static void opened(const struct spot *spot, const char *mode) {
    if (spot->kind == INSIDE && strpbrk(mode, "wa+")) clear_gone(spot->rel);
}

FILE *__wrap_fopen(const char *path, const char *mode) {
    struct spot spot;
    char saved[VFD_PATH];
    const char *use = for_stream(path, mode, &spot, saved);
    if (!use && path) return NULL;
    FILE *file = __real_fopen(use, mode);
    if (file) opened(&spot, mode);
    return file;
}

FILE *__wrap_freopen(const char *path, const char *mode, FILE *stream) {
    struct spot spot;
    char saved[VFD_PATH];
    if (!path) return __real_freopen(path, mode, stream);
    const char *use = for_stream(path, mode, &spot, saved);
    if (!use) {
        int reason = errno;
        fclose(stream);
        errno = reason;
        return NULL;
    }
    FILE *file = __real_freopen(use, mode, stream);
    if (file) opened(&spot, mode);
    return file;
}

int __wrap_open(const char *path, int flags, ...) {
    struct spot spot;
    char saved[VFD_PATH];
    int mode = 0;
    if (flags & O_CREAT) {
        va_list args;
        va_start(args, flags);
        mode = va_arg(args, int);
        va_end(args);
    }
    locate(path, &spot);
    if (spot.kind == OUTSIDE) return __real_open(path, flags, mode);
    if ((flags & O_ACCMODE) == O_RDONLY && !(flags & (O_CREAT | O_TRUNC | O_APPEND))) {
        const char *use = to_read(&spot, saved);
        return use ? __real_open(use, flags, mode) : -1;
    }
    if (prepare_write(&spot, flags & O_CREAT, flags & O_TRUNC, (flags & O_CREAT) && (flags & O_EXCL), saved)) return -1;
    if ((flags & O_TRUNC) && !(flags & O_CREAT)) { /* the file may be only in the package so far */
        flags |= O_CREAT;
        mode = 0666;
    }
    int file = __real_open(saved, flags, mode);
    if (file >= 0) clear_gone(spot.rel);
    return file;
}

static int status_of(const char *path, struct stat *status, int (*real)(const char *, struct stat *)) {
    struct spot spot;
    char saved[VFD_PATH];
    locate(path, &spot);
    if (spot.kind == TOO_LONG) return -1;
    if (spot.kind != INSIDE || !*spot.rel) return real(spot.source, status);
    if (!join(saved, SAVED_ROOT, spot.rel) && !saved_stat(saved, status, real)) return 0;
    if (gone(spot.rel)) {
        errno = ENOENT;
        return -1;
    }
    return real(spot.source, status);
}

int __wrap_stat(const char *path, struct stat *status) { return status_of(path, status, __real_stat); }
int __wrap_lstat(const char *path, struct stat *status) { return status_of(path, status, __real_lstat); }

/* A packaged file can be "written": the write goes to the saved copy. */
int __wrap_access(const char *path, int mode) {
    struct spot spot;
    struct stat status;
    locate(path, &spot);
    if (spot.kind != INSIDE || !*spot.rel) return __real_access(spot.source, mode);
    if (look(spot.rel, &status) != NOWHERE) return 0;
    errno = ENOENT;
    return -1;
}

int __wrap_truncate(const char *path, off_t length) {
    struct spot spot;
    char saved[VFD_PATH];
    locate(path, &spot);
    if (spot.kind == OUTSIDE) return __real_truncate(path, length);
    if (prepare_write(&spot, 0, 0, 0, saved)) return -1;
    return __real_truncate(saved, length);
}

int __wrap_mkdir(const char *path, mode_t mode) {
    struct spot spot;
    struct stat status;
    char saved[VFD_PATH];
    locate(path, &spot);
    if (spot.kind == OUTSIDE) return __real_mkdir(path, mode);
    if (spot.kind == CLIMBED) errno = EACCES;
    if (spot.kind != INSIDE) return -1;
    if (look(spot.rel, &status) != NOWHERE) {
        errno = EEXIST;
        return -1;
    }
    if (!has_parent(spot.rel) || join(saved, SAVED_ROOT, spot.rel)) return -1;
    make_parents(saved);
    if (__real_mkdir(saved, mode)) return -1;
    clear_gone(spot.rel);
    return 0;
}

/* ---- folder listings ---- */

static const char listing_mark;

/* Stands in for a DIR when a folder's contents come from both places. */
struct listing {
    const void *mark;
    struct dirent *entries;
    size_t count, space, next;
};

static struct listing *ours(DIR *folder) {
    struct listing *listing = (struct listing *)folder;
    return listing && listing->mark == &listing_mark ? listing : NULL;
}

static void discard(struct listing *listing) {
    listing->mark = NULL;
    free(listing->entries);
    free(listing);
}

static int ends_with(const char *name, const char *suffix) {
    size_t length = strlen(name), end = strlen(suffix);
    return length >= end && !strcmp(name + length - end, suffix);
}

static int add_entries(struct listing *listing, const char *path, const char *rel, int packaged) {
    DIR *folder = __real_opendir(path);
    if (!folder) return 0;
    struct dirent *entry;
    int ok = 1;
    while (ok && (entry = __real_readdir(folder))) {
        const char *name = entry->d_name;
        if (!strcmp(name, ".") || !strcmp(name, "..") || ends_with(name, NEW_SUFFIX)) continue;
        size_t length = strlen(name);
        if (ends_with(name, OLD_SUFFIX)) { /* shown under its own name, unless that is here too */
            char own[VFD_PATH];
            struct stat status;
            length -= strlen(OLD_SUFFIX);
            if (packaged || snprintf(own, sizeof own, "%s/%.*s", path, (int)length, name) >= (int)sizeof own
                || !__real_stat(own, &status))
                continue;
        }
        if (packaged) {
            char child[VFD_PATH], note[VFD_PATH];
            struct stat status;
            size_t i = 0;
            while (i < listing->count && strcmp(listing->entries[i].d_name, name)) i++;
            if (i < listing->count) continue;
            if (snprintf(child, sizeof child, "%s%s%s", rel, *rel ? "/" : "", name) < (int)sizeof child
                && !marker(note, child) && !__real_stat(note, &status))
                continue;
        }
        if (listing->count == listing->space) {
            size_t space = listing->space ? listing->space * 2 : 32;
            struct dirent *entries = realloc(listing->entries, space * sizeof *entries);
            if (!entries) {
                ok = 0;
                break;
            }
            listing->entries = entries;
            listing->space = space;
        }
        struct dirent *slot = &listing->entries[listing->count++];
        memset(slot, 0, sizeof *slot);
        memcpy(slot, entry, offsetof(struct dirent, d_name) + length); /* the rest is zero */
    }
    __real_closedir(folder);
    return ok ? 0 : -1;
}

static struct listing *merged(const struct spot *spot) {
    char path[VFD_PATH];
    struct listing *listing = calloc(1, sizeof *listing);
    if (!listing) return NULL;
    listing->mark = &listing_mark;
    if ((!join(path, SAVED_ROOT, spot->rel) && add_entries(listing, path, spot->rel, 0))
        || (!gone(spot->rel) && add_entries(listing, spot->source, spot->rel, 1))) {
        discard(listing);
        errno = ENOMEM;
        return NULL;
    }
    return listing;
}

DIR *__wrap_opendir(const char *path) {
    struct spot spot;
    struct stat status;
    char other[VFD_PATH];
    locate(path, &spot);
    if (spot.kind == TOO_LONG) return NULL;
    if (spot.kind != INSIDE) return __real_opendir(spot.source);
    if (look(spot.rel, &status) == NOWHERE) {
        errno = ENOENT;
        return NULL;
    }
    if (!S_ISDIR(status.st_mode)) {
        errno = ENOTDIR;
        return NULL;
    }
    int changed = (!join(other, SAVED_ROOT, spot.rel) && !__real_stat(other, &status))
                  || (!join(other, REMOVED_ROOT, spot.rel) && !__real_stat(other, &status));
    return changed ? (DIR *)merged(&spot) : __real_opendir(spot.source);
}

struct dirent *__wrap_readdir(DIR *folder) {
    struct listing *listing = ours(folder);
    if (!listing) return __real_readdir(folder);
    return listing->next < listing->count ? &listing->entries[listing->next++] : NULL;
}

int __wrap_readdir_r(DIR *folder, struct dirent *entry, struct dirent **result) {
    struct listing *listing = ours(folder);
    if (!listing) return __real_readdir_r(folder, entry, result);
    *result = NULL;
    if (listing->next < listing->count) {
        *entry = listing->entries[listing->next++];
        *result = entry;
    }
    return 0;
}

int __wrap_closedir(DIR *folder) {
    struct listing *listing = ours(folder);
    if (!listing) return __real_closedir(folder);
    discard(listing);
    return 0;
}

void __wrap_rewinddir(DIR *folder) {
    struct listing *listing = ours(folder);
    if (listing) listing->next = 0;
    else __real_rewinddir(folder);
}

void __wrap_seekdir(DIR *folder, long position) {
    struct listing *listing = ours(folder);
    if (listing) listing->next = position < 0 ? 0 : (size_t)position;
    else __real_seekdir(folder, position);
}

long __wrap_telldir(DIR *folder) {
    struct listing *listing = ours(folder);
    return listing ? (long)listing->next : __real_telldir(folder);
}

int __wrap_dirfd(DIR *folder) {
    if (!ours(folder)) return __real_dirfd(folder);
    errno = ENOTSUP;
    return -1;
}

/* ---- deleting and renaming ---- */

enum { EITHER, A_FILE, A_FOLDER };

static int delete_inside(const struct spot *spot, int wanted) {
    struct stat status, packaged;
    char saved[VFD_PATH];
    if (spot->kind == TOO_LONG) return -1;
    if (spot->kind == CLIMBED || !*spot->rel) {
        errno = EACCES;
        return -1;
    }
    if (join(saved, SAVED_ROOT, spot->rel)) return -1;
    int where = look(spot->rel, &status);
    if (where == NOWHERE) {
        errno = ENOENT;
        return -1;
    }
    int folder = S_ISDIR(status.st_mode);
    if (folder) {
        if (wanted == A_FILE) {
            errno = EISDIR;
            return -1;
        }
        struct listing *listing = merged(spot);
        if (!listing) return -1;
        size_t count = listing->count;
        discard(listing);
        if (count) {
            errno = ENOTEMPTY;
            return -1;
        }
    } else if (wanted == A_FOLDER) {
        errno = ENOTDIR;
        return -1;
    }
    /* The note goes in first. Stopped before the saved copy is gone, that copy still wins over it; the other
     * way round, the packaged file would come back. */
    int added = 0;
    if (in_package(spot->rel, &packaged) && mark_gone(spot->rel, &added)) return -1;
    if (where == IN_SAVED) {
        drop_leftovers(saved);
        if (folder ? __real_rmdir(saved) : __real_unlink(saved)) {
            if (added) clear_gone(spot->rel);
            return -1;
        }
    }
    return 0;
}

int __wrap_remove(const char *path) {
    struct spot spot;
    locate(path, &spot);
    return spot.kind == OUTSIDE ? __real_remove(path) : delete_inside(&spot, EITHER);
}

int __wrap_unlink(const char *path) {
    struct spot spot;
    locate(path, &spot);
    return spot.kind == OUTSIDE ? __real_unlink(path) : delete_inside(&spot, A_FILE);
}

int __wrap_rmdir(const char *path) {
    struct spot spot;
    locate(path, &spot);
    return spot.kind == OUTSIDE ? __real_rmdir(path) : delete_inside(&spot, A_FOLDER);
}

int __wrap_rename(const char *from, const char *to) {
    struct spot old, new;
    struct stat status, target, packaged;
    char old_saved[VFD_PATH], new_saved[VFD_PATH];
    locate(from, &old);
    locate(to, &new);
    if (old.kind == OUTSIDE && new.kind == OUTSIDE) return __real_rename(from, to);
    if (old.kind == TOO_LONG || new.kind == TOO_LONG) return -1;
    if (old.kind == CLIMBED || new.kind == CLIMBED || (old.kind == INSIDE && !*old.rel)
        || (new.kind == INSIDE && !*new.rel)) {
        errno = EACCES;
        return -1;
    }

    /* what is being moved, and where its bytes are now */
    const char *source = from, *destination = to;
    int where = IN_SAVED, held = 0;
    if (old.kind == INSIDE) {
        where = look(old.rel, &status);
        if (where == NOWHERE) {
            errno = ENOENT;
            return -1;
        }
        if (join(old_saved, SAVED_ROOT, old.rel)) return -1;
        source = where == IN_SAVED ? old_saved : old.source;
        held = in_package(old.rel, &packaged);
    } else if (__real_stat(from, &status)) {
        return -1;
    }
    int folder = S_ISDIR(status.st_mode);
    if (folder && held) {
        vfd_log("VitaForge: the game tried to rename the packaged folder '%s', which is not supported", old.rel);
        errno = EACCES;
        return -1;
    }

    int same = old.kind == INSIDE && new.kind == INSIDE && !strcasecmp(old.rel, new.rel);
    int recased = same && where == IN_SAVED;
    if (new.kind == INSIDE) {
        if (same && !strcmp(old.rel, new.rel)) return 0;
        if (!has_parent(new.rel) || join(new_saved, SAVED_ROOT, new.rel)) return -1;
        /* to the Vita, what is already under the new name is then the source itself */
        int there = recased ? NOWHERE : look(new.rel, &target);
        if (there != NOWHERE) {
            if (folder != !!S_ISDIR(target.st_mode)) {
                errno = folder ? ENOTDIR : EISDIR;
                return -1;
            }
            if (folder) {
                struct listing *listing = merged(&new);
                if (!listing) return -1;
                size_t count = listing->count;
                discard(listing);
                if (count) {
                    errno = ENOTEMPTY;
                    return -1;
                }
                if (there == IN_SAVED && __real_rmdir(new_saved)) return -1;
            }
        }
        destination = new_saved;
        make_parents(new_saved);
    }

    /* A saved copy is noted as gone before it moves, for the same reason as when deleting. A file only in the
     * package is noted after it is copied: stopped the other way round, neither name would have it. */
    int added = 0;
    if (where == IN_PACKAGE) {
        int existed = !__real_stat(destination, &target);
        if (copy_file(source, destination, new.kind == INSIDE)) return -1;
        if (mark_gone(old.rel, &added)) {
            int reason = errno;
            if (!existed) __real_unlink(destination);
            errno = reason;
            return -1;
        }
    } else {
        if (old.kind == INSIDE) {
            if (held && mark_gone(old.rel, &added)) return -1;
            drop_leftovers(old_saved);
        }
        if (recased ? change_case(source, destination)
            : folder || new.kind != INSIDE ? __real_rename(source, destination)
                                           : put_in_place(source, destination)) {
            if (added) clear_gone(old.rel);
            return -1;
        }
    }
    /* to the Vita, names that differ only in case share one note, which must stay for the old one */
    if (new.kind == INSIDE && !same) clear_gone(new.rel);
    return 0;
}

/* ---- the current folder ---- */

int __wrap_chdir(const char *path) {
    struct spot spot;
    struct stat status;
    char saved[VFD_PATH];
    locate(path, &spot);
    if (spot.kind == TOO_LONG) return -1;
    if (spot.kind != INSIDE || !*spot.rel) return __real_chdir(spot.source);
    if (!gone(spot.rel) && in_package(spot.rel, &status)) return __real_chdir(spot.source);
    if (look(spot.rel, &status) == NOWHERE) {
        errno = ENOENT;
        return -1;
    }
    return join(saved, SAVED_ROOT, spot.rel) ? -1 : __real_chdir(saved);
}

/* A folder that only the saved side has still looks like part of the game's folder. */
char *__wrap_getcwd(char *buffer, size_t size) {
    char now[VFD_PATH], shown[VFD_PATH];
    if (buffer && !size) {
        errno = EINVAL;
        return NULL;
    }
    if (!__real_getcwd(now, sizeof now)) return NULL;
    const char *rest = under(now, SAVED_ROOT);
    /* app0:/name, with the slash, as the Vita reports a folder of its own */
    if (rest && snprintf(shown, sizeof shown, "%s%s%s", VFD_PACKAGE_ROOT, *rest ? "/" : "", rest) >= (int)sizeof shown) {
        errno = ENAMETOOLONG;
        return NULL;
    }
    const char *report = rest ? shown : now;
    size_t length = strlen(report) + 1;
    if (size && length > size) {
        errno = ERANGE;
        return NULL;
    }
    if (!buffer && !(buffer = malloc(size ? size : length))) return NULL;
    memcpy(buffer, report, length);
    return buffer;
}

#ifdef VFD_SDL
#include <SDL_stdinc.h>

static void folder_name(char *out, size_t size, const char *name) {
    size_t used = 0;
    for (; name && *name && used + 1 < size; name++) out[used++] = strchr("/\\:", *name) ? '_' : *name;
    out[used] = 0;
    if (!strcmp(out, ".") || !strcmp(out, "..")) out[0] = '_';
}

/* SDL would use ux0:data/<organisation>/<name>/, which a real port of the game may already own. */
char *__wrap_SDL_GetPrefPath(const char *organisation, const char *application) {
    char first[128], second[128], path[VFD_PATH];
    folder_name(first, sizeof first, organisation);
    folder_name(second, sizeof second, application);
    if (snprintf(path, sizeof path, "%s/pref/%s%s%s%s", VFD_OWN_ROOT, first, *first ? "/" : "", second,
                 *second ? "/" : "") >= (int)sizeof path)
        return NULL;
    make_parents(path);
    return SDL_strdup(path);
}
#endif

const char *vfd_home(void) {
    make_parents(VFD_OWN_ROOT "/home/");
    return VFD_OWN_ROOT "/home";
}

/* ---- VitaForge's own messages ---- */

void vfd_log(const char *format, ...) {
    static int started;
    char line[512];
    va_list args;
    va_start(args, format);
    vsnprintf(line, sizeof line, format, args);
    va_end(args);
    fprintf(stderr, "%s\n", line); /* unbuffered, so the emulator's log has it even if the game never exits */
    const char *path = VFD_OWN_ROOT "/vitaforge-log.txt";
    make_parents(path);
    FILE *file = __real_fopen(path, started ? "a" : "w"); /* one run's messages */
    if (!file) return;
    started = 1;
    fprintf(file, "%s\n", line);
    fclose(file);
}
