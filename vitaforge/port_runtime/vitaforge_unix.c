/* Calls a Linux game may make that the Vita's C library leaves out. SPDX-License-Identifier: MIT
 *
 * They answer as a computer with one user would, so a game that asks where to keep its saves is sent to the
 * draft's own folder. All are weak: a game that brings its own keeps it.
 */
#include <errno.h>
#include <pwd.h>
#include <signal.h>
#include <stdio.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "vitaforge_files.h"

#define STAND_IN __attribute__((weak))

static struct passwd *player(void) {
    static struct passwd entry;
    static char name[] = "player", none[] = "";
    entry.pw_name = name;
    entry.pw_passwd = none;
    entry.pw_gecos = name;
    entry.pw_dir = (char *)vfd_home();
    entry.pw_shell = none;
    return &entry;
}

STAND_IN struct passwd *getpwuid(uid_t user) {
    (void)user;
    return player();
}

STAND_IN struct passwd *getpwnam(const char *name) {
    (void)name;
    return player();
}

STAND_IN char *getlogin(void) { return player()->pw_name; }

STAND_IN mode_t umask(mode_t mask) {
    (void)mask;
    return 0;
}

STAND_IN int sigaction(int number, const struct sigaction *wanted, struct sigaction *before) {
    (void)number;
    (void)wanted;
    (void)before;
    errno = ENOSYS;
    return -1;
}

#ifdef __vita__
/* Names for large files, which this C library's headers offer and its library does not have. */
FILE *fopen64(const char *path, const char *mode);
STAND_IN FILE *fopen64(const char *path, const char *mode) { return fopen(path, mode); }
STAND_IN int fseeko64(FILE *file, _off64_t offset, int whence) { return fseeko(file, (off_t)offset, whence); }
STAND_IN _off64_t ftello64(FILE *file) { return ftello(file); }
#endif
