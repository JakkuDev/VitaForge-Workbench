/* Stands in for the Vita's file calls, so the PC tests can stop a game part-way or make a call fail.
 * VitaSDK's _rename_r removes the target and only then calls sceIoRename, and names on the Vita ignore case.
 * The redirect is built for these tests with its __real_ calls naming these.
 *   VFD_STOP_AT=N  ends the program at the Nth step, before or just after a delete or rename, as a crash would.
 *   VFD_FAIL=text  makes changing any path that holds the text fail, as on a full card.
 * SPDX-License-Identifier: MIT */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>

FILE *__real_fopen(const char *path, const char *mode);
FILE *__real_freopen(const char *path, const char *mode, FILE *stream);
int __real_open(const char *path, int flags, ...);
int __real_rename(const char *from, const char *to);
int __real_remove(const char *path);
int __real_unlink(const char *path);

/* Lets the harness act while a rename is under way. */
void (*stand_in_before_rename)(const char *from, const char *to);

static void step(void) {
    static int count;
    const char *stop = getenv("VFD_STOP_AT");
    if (stop && ++count == atoi(stop)) _exit(9);
}

static int fails(const char *path) {
    const char *text = getenv("VFD_FAIL");
    if (!text || !strstr(path, text)) return 0;
    errno = ENOSPC;
    return 1;
}

FILE *stand_in_fopen(const char *path, const char *mode) {
    return strpbrk(mode, "wa+") && fails(path) ? NULL : __real_fopen(path, mode);
}

FILE *stand_in_freopen(const char *path, const char *mode, FILE *stream) {
    if (strpbrk(mode, "wa+") && fails(path)) {
        fclose(stream);
        errno = ENOSPC;
        return NULL;
    }
    return __real_freopen(path, mode, stream);
}

int stand_in_open(const char *path, int flags, ...) {
    va_list args;
    va_start(args, flags);
    int mode = flags & O_CREAT ? va_arg(args, int) : 0;
    va_end(args);
    if (((flags & O_ACCMODE) != O_RDONLY || (flags & O_CREAT)) && fails(path)) return -1;
    return __real_open(path, flags, mode);
}

int stand_in_rename(const char *from, const char *to) {
    if (stand_in_before_rename) stand_in_before_rename(from, to);
    if (fails(to)) return -1;
    if (!strcmp(from, to)) return 0;
    step();
    __real_remove(strcasecmp(from, to) ? to : from); /* one file to the Vita: removing the target removes both */
    step();
    int result = __real_rename(from, to), reason = errno;
    step();
    errno = reason;
    return result;
}

int stand_in_unlink(const char *path) {
    if (fails(path)) return -1;
    step();
    int result = __real_unlink(path), reason = errno;
    step();
    errno = reason;
    return result;
}
