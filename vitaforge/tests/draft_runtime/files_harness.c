/* A stand-in game for the draft's file redirect. It uses ordinary C and POSIX calls on its own files, as a PC
 * game would. The test builds it with the redirect, with folders standing in for app0: and the draft's own
 * folder, and starts it in the package folder, as a Vita game starts in app0:.
 * SPDX-License-Identifier: MIT */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#ifdef VFD_STAND_IN
#include <pthread.h>
#endif
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#ifdef VFD_SDL
#include <SDL_stdinc.h>
#endif

void vfd_log(const char *format, ...);

#define CHECK(condition) do { if (!(condition)) { \
    printf("line %d: %s (errno %d: %s)\n", __LINE__, #condition, errno, strerror(errno)); exit(1); } } while (0)
#define FAILS(call, code) CHECK((errno = 0, (call) == -1) && errno == (code))
#define NO_FILE(path, mode, code) CHECK((errno = 0, fopen(path, mode) == NULL) && errno == (code))

static const char *slurp(const char *path) {
    static char buffers[4][512];
    static int next;
    char *out = buffers[next++ % 4];
    FILE *file = fopen(path, "rb");
    if (!file) return "(cannot open)";
    size_t length = fread(out, 1, sizeof buffers[0] - 1, file);
    out[length] = 0;
    fclose(file);
    return out;
}

static int holds(const char *path, const char *text) {
    const char *found = slurp(path);
    if (strcmp(found, text)) printf("%s holds \"%s\"\n", path, found);
    return !strcmp(found, text);
}

static int missing(const char *path) {
    struct stat status;
    FILE *file = fopen(path, "rb");
    if (file) {
        fclose(file);
        return 0;
    }
    return stat(path, &status) == -1 && access(path, F_OK) == -1;
}

static void put(const char *path, const char *mode, const char *text) {
    FILE *file = fopen(path, mode);
    CHECK(file != NULL);
    CHECK(fputs(text, file) >= 0);
    CHECK(fclose(file) == 0);
}

static int by_name(const void *a, const void *b) { return strcmp(a, b); }

/* Every Vita package also holds these, so a Vita run of this program sees them beside its own files. */
static int in_every_package(const char *name) {
    return !strcmp(name, "eboot.bin") || !strcmp(name, "sce_sys") || !strcmp(name, "vitaforge-settings.txt");
}

/* The folder's entries, sorted and separated by spaces. */
static const char *list(const char *path) {
    static char out[1024], names[64][64];
    int count = 0;
    DIR *folder = opendir(path);
    if (!folder) return "(cannot open)";
    struct dirent *entry;
    while (count < 64 && (entry = readdir(folder)))
        if (strcmp(entry->d_name, ".") && strcmp(entry->d_name, "..") && !in_every_package(entry->d_name)) snprintf(names[count++], 64, "%.63s", entry->d_name);
    CHECK(closedir(folder) == 0);
    qsort(names, count, 64, by_name);
    out[0] = 0;
    for (int i = 0; i < count; i++) snprintf(out + strlen(out), sizeof out - strlen(out), "%s%s", i ? " " : "", names[i]);
    return out;
}

static int lists(const char *path, const char *expected) {
    const char *found = list(path);
    if (strcmp(found, expected)) printf("%s lists \"%s\"\n", path, found);
    return !strcmp(found, expected);
}

static void write_files(void) {
    CHECK(holds("settings.cfg", "packaged\n"));
    put("settings.cfg", "w", "mine\n");
    CHECK(holds("settings.cfg", "mine\n"));
    CHECK(holds("app0:settings.cfg", "mine\n"));
    CHECK(holds("app0:/settings.cfg", "mine\n"));
    CHECK(holds("./data/../settings.cfg", "mine\n"));
    put("new.sav", "wb", "fresh");
    CHECK(holds("app0:new.sav", "fresh"));
    put("app0:data/made.txt", "w", "x");
    CHECK(holds("data/made.txt", "x"));
    NO_FILE("nowhere/file", "w", ENOENT);
}

static void written_again(void) {
    CHECK(holds("settings.cfg", "mine\n"));
    CHECK(holds("new.sav", "fresh"));
    CHECK(holds("data/made.txt", "x"));
}

static void append(void) {
    put("history.txt", "a", "two\n");
    CHECK(holds("history.txt", "one\ntwo\n"));
    FILE *file = fopen("save/slot0.sav", "r+");
    CHECK(file != NULL);
    CHECK(fputc('F', file) == 'F' && fclose(file) == 0);
    CHECK(holds("save/slot0.sav", "Fmpty\n"));
    file = fopen("data/level.txt", "r");
    CHECK(file != NULL);
    file = freopen("data/intro.txt", "a", file);
    CHECK(file != NULL);
    CHECK(fputs("more\n", file) >= 0 && fclose(file) == 0);
    CHECK(holds("data/intro.txt", "intro\nmore\n"));
    NO_FILE("absent.txt", "r+", ENOENT);
}

static void folders(void) {
    CHECK(mkdir("profiles", 0777) == 0);
    FAILS(mkdir("profiles", 0777), EEXIST);
    FAILS(mkdir("data", 0777), EEXIST);
    put("profiles/a", "w", "1");
    CHECK(holds("app0:profiles/a", "1"));
    CHECK(lists("profiles", "a"));
    put("save/slot1.sav", "w", "new");
    CHECK(lists("save", "slot0.sav slot1.sav"));
    put("save/slot0.sav", "w", "over");
    CHECK(lists("app0:save", "slot0.sav slot1.sav"));
    CHECK(lists(".", "data history.txt profiles save settings.cfg"));
    CHECK(lists("data", "intro.txt level.txt"));
    DIR *folder = opendir("save");
    CHECK(folder != NULL && readdir(folder) != NULL);
    rewinddir(folder);
    int entries = 0;
    struct dirent *entry;
    while ((entry = readdir(folder)))
        if (entry->d_name[0] != '.' && !in_every_package(entry->d_name)) entries++;
    CHECK(entries == 2 && closedir(folder) == 0);
    FAILS(opendir("nothing") ? 0 : -1, ENOENT);
}

static void delete_files(void) {
    CHECK(remove("settings.cfg") == 0);
    CHECK(missing("settings.cfg"));
    CHECK(missing("app0:settings.cfg"));
    CHECK(lists(".", "data history.txt save"));
    FAILS(remove("settings.cfg"), ENOENT);
    put("settings.cfg", "a", "again");
    CHECK(holds("settings.cfg", "again"));
    put("data/level.txt", "w", "changed");
    CHECK(unlink("data/level.txt") == 0);
    CHECK(missing("data/level.txt"));
    FAILS(rmdir("save"), ENOTEMPTY);
    CHECK(remove("save/slot0.sav") == 0);
    CHECK(rmdir("save") == 0);
    CHECK(missing("save"));
    CHECK(mkdir("save", 0777) == 0);
    CHECK(lists("save", ""));
}

static void still_deleted(void) {
    CHECK(missing("data/level.txt"));
    CHECK(missing("save/slot0.sav"));
    CHECK(lists("save", ""));
    CHECK(lists("data", "intro.txt"));
    CHECK(holds("settings.cfg", "again"));
}

static void rename_files(void) {
    put("settings.tmp", "w", "v2");
    CHECK(rename("settings.tmp", "settings.cfg") == 0);
    CHECK(holds("settings.cfg", "v2"));
    CHECK(missing("settings.tmp"));
    put("settings.tmp", "w", "v3");
    CHECK(rename("settings.tmp", "app0:settings.cfg") == 0);
    CHECK(holds("settings.cfg", "v3"));
    CHECK(rename("data/level.txt", "data/old-level.txt") == 0);
    CHECK(missing("data/level.txt"));
    CHECK(holds("data/old-level.txt", "level\n"));
    CHECK(lists("data", "intro.txt old-level.txt"));
    FAILS(rename("nothing", "x"), ENOENT);
    CHECK(mkdir("tmpdir", 0777) == 0);
    put("tmpdir/f", "w", "f");
    CHECK(rename("tmpdir", "kept") == 0);
    CHECK(holds("kept/f", "f"));
    CHECK(missing("tmpdir"));
    FAILS(rename("data", "data2"), EACCES); /* a folder the package holds */
}

static void low_level(void) {
    int fd = open("low.bin", O_WRONLY | O_CREAT | O_TRUNC, 0666);
    CHECK(fd >= 0 && write(fd, "abc", 3) == 3 && close(fd) == 0);
    CHECK(holds("low.bin", "abc"));
    FAILS(open("low.bin", O_WRONLY | O_CREAT | O_EXCL, 0666), EEXIST);
    FAILS(open("data/intro.txt", O_WRONLY | O_CREAT | O_EXCL, 0666), EEXIST);
    fd = open("settings.cfg", O_RDWR);
    CHECK(fd >= 0 && write(fd, "P", 1) == 1 && close(fd) == 0);
    CHECK(holds("settings.cfg", "Packaged\n"));
    CHECK(truncate("history.txt", 2) == 0);
    struct stat status;
    CHECK(stat("history.txt", &status) == 0 && status.st_size == 2);
    CHECK(lstat("app0:history.txt", &status) == 0 && status.st_size == 2);
    CHECK(access("data/level.txt", W_OK) == 0);
    FAILS(open("missing", O_WRONLY), ENOENT);
    char read_back[8] = {0};
    fd = open("data/level.txt", O_RDONLY);
    CHECK(fd >= 0 && read(fd, read_back, 5) == 5 && close(fd) == 0);
    CHECK(!strcmp(read_back, "level"));
}

static void change_folder(void) {
    char where[1024];
    CHECK(chdir("data") == 0);
    put("level.txt", "w", "cd");
    CHECK(holds("app0:data/level.txt", "cd"));
    CHECK(holds("../settings.cfg", "packaged\n"));
    CHECK(chdir("..") == 0);
    CHECK(mkdir("mine", 0777) == 0);
    CHECK(chdir("mine") == 0);
    put("m", "w", "m");
    CHECK(holds("app0:mine/m", "m"));
    CHECK(holds("../data/intro.txt", "intro\n"));
    CHECK(lists(".", "m"));
    CHECK(getcwd(where, sizeof where) != NULL);
    CHECK(!strcmp(where, VFD_PACKAGE_ROOT "/mine"));
}

static void climb_out(void) {
    NO_FILE("../outside", "w", EACCES);
    NO_FILE("app0:../outside", "w", EACCES);
    NO_FILE("data/../../outside", "a", EACCES);
    FAILS(mkdir("../outside-folder", 0777), EACCES);
    FAILS(rename("settings.cfg", "../outside"), EACCES);
    FAILS(remove("app0:../outside"), EACCES);
    FAILS(open("../outside", O_WRONLY | O_CREAT, 0666), EACCES);
}

/* The Vita reads /name as a path on the current folder's drive, so from app0: it is the game's own. */
static void rooted(void) {
    CHECK(holds("/settings.cfg", "packaged\n"));
    put("/rooted.cfg", "w", "r");
    CHECK(holds("rooted.cfg", "r"));
    FAILS(open("/../outside", O_WRONLY | O_CREAT, 0666), EACCES);
}

#ifdef VFD_SDL
static void preference_folder(void) {
    char *first = SDL_GetPrefPath("team", "game"), *odd = SDL_GetPrefPath("..", "a/../../b");
    CHECK(first && odd);
    CHECK(!strcmp(first, VFD_OWN_ROOT "/pref/team/game/"));
    CHECK(!strcmp(odd, VFD_OWN_ROOT "/pref/_./a_.._.._b/"));
    struct stat status;
    CHECK(stat(first, &status) == 0 && S_ISDIR(status.st_mode));
    CHECK(stat(odd, &status) == 0 && S_ISDIR(status.st_mode));
}
#endif

/* A full path to another place is the game's own choice, and is left as it is. */
static void elsewhere(const char *folder) {
    char path[1024], other[1024];
    snprintf(path, sizeof path, "%s/a", folder);
    snprintf(other, sizeof other, "%s/b", folder);
    put(path, "w", "a");
    CHECK(holds(path, "a"));
    CHECK(rename(path, other) == 0);
    CHECK(lists(folder, "b"));
    put(path, "w", "again");
    CHECK(remove(other) == 0);
}

/* Emptying a file that is only in the package, without asking to create it. */
static void empty_packaged(void) {
    int fd = open("settings.cfg", O_WRONLY | O_TRUNC);
    CHECK(fd >= 0 && write(fd, "t", 1) == 1 && close(fd) == 0);
    CHECK(holds("settings.cfg", "t"));
    fd = open("app0:data/level.txt", O_RDWR | O_TRUNC);
    CHECK(fd >= 0 && close(fd) == 0);
    CHECK(holds("data/level.txt", ""));
    FAILS(open("absent.txt", O_WRONLY | O_TRUNC), ENOENT);
    CHECK(remove("history.txt") == 0);
    FAILS(open("history.txt", O_WRONLY | O_TRUNC), ENOENT);
}

#ifdef VFD_STAND_IN
/* A save replaced the careful way: written under another name, then renamed over the old one. */
static void replace_save(const char *source) {
    if (!strcmp(source, "settings.tmp")) put(source, "w", "new\n");
    CHECK(rename(source, "settings.cfg") == 0);
}

/* The next run, after the game stopped somewhere in that rename. The save is the old one or the new one. */
static void save_survived(const char *first, const char *newer) {
    struct stat status;
    if (!strcmp(first, "list")) {
        const char *found = list(".");
        if (!strstr(found, "settings.cfg") || strstr(found, "#vfd")) printf(". lists \"%s\"\n", found);
        CHECK(strstr(found, "settings.cfg") && !strstr(found, "#vfd"));
    } else if (!strcmp(first, "stat")) {
        CHECK(stat("settings.cfg", &status) == 0);
        CHECK(status.st_size == 4 || status.st_size == (off_t)strlen(newer));
    } else if (!strcmp(first, "access")) {
        CHECK(access("settings.cfg", F_OK) == 0);
    } else if (!strcmp(first, "open")) {
        int fd = open("settings.cfg", O_RDONLY);
        CHECK(fd >= 0 && close(fd) == 0);
    } else if (!strcmp(first, "delete")) {
        CHECK(remove("settings.cfg") == 0);
        CHECK(missing("settings.cfg"));
        return;
    } else if (!strcmp(first, "move")) {
        CHECK(rename("settings.cfg", "moved.cfg") == 0);
        CHECK(missing("settings.cfg"));
        CHECK(rename("moved.cfg", "settings.cfg") == 0);
    }
    const char *found = slurp("settings.cfg");
    if (strcmp(found, "old\n") && strcmp(found, newer)) printf("settings.cfg holds \"%s\"\n", found);
    CHECK(!strcmp(found, "old\n") || !strcmp(found, newer));
}

static void stays_deleted(void) {
    CHECK(missing("settings.cfg"));
    CHECK(!strstr(list("."), "settings.cfg"));
}

/* Names that differ only in case are one file on the Vita. */
static void recase(void) {
    put("Hero.sav", "w", "hero");
    CHECK(rename("Hero.sav", "hero.sav") == 0);
    CHECK(holds("hero.sav", "hero"));
    CHECK(mkdir("Slots", 0777) == 0);
    put("Slots/a", "w", "a");
    CHECK(rename("Slots", "slots") == 0);
    CHECK(holds("slots/a", "a"));
    CHECK(mkdir("Empty", 0777) == 0);
    CHECK(rename("Empty", "empty") == 0);
    CHECK(lists(".", "data empty hero.sav history.txt save settings.cfg slots"));
}

/* After a stop, whichever of the two names the game asks for gives the file (the Vita takes either). */
static void recase_survived(void) {
    CHECK(!strcmp(slurp("Hero.sav"), "hero") || !strcmp(slurp("hero.sav"), "hero"));
}

static void delete_save(void) {
    CHECK(remove("settings.cfg") == 0);
    CHECK(missing("settings.cfg"));
}

static void move_save(void) {
    CHECK(rename("settings.cfg", "kept.cfg") == 0);
    CHECK(holds("kept.cfg", "old\n"));
    CHECK(missing("settings.cfg"));
}

/* The next run, after a stop while deleting or moving a save that the package also has: the save or nothing. */
static void not_back(const char *first, int moved) {
    struct stat status;
    if (!strcmp(first, "list")) list(".");
    else if (!strcmp(first, "stat")) stat("settings.cfg", &status);
    const char *found = slurp("settings.cfg");
    if (!strcmp(found, "old\n")) return;
    if (!missing("settings.cfg")) printf("settings.cfg holds \"%s\"\n", slurp("settings.cfg"));
    CHECK(missing("settings.cfg"));
    CHECK(!strstr(list("."), "settings.cfg"));
    if (moved) CHECK(holds("kept.cfg", "old\n"));
}

/* Making a deleted file again, with no room for it. */
static void remake_fails(void) {
    CHECK(remove("data/level.txt") == 0);
    NO_FILE("data/level.txt", "w", ENOSPC);
    CHECK(missing("data/level.txt"));
    FILE *file = fopen("data/intro.txt", "r");
    CHECK(file != NULL);
    CHECK((errno = 0, freopen("data/level.txt", "a", file) == NULL) && errno == ENOSPC);
    CHECK(missing("data/level.txt"));
    FAILS(open("data/level.txt", O_WRONLY | O_CREAT, 0666), ENOSPC);
    CHECK(missing("data/level.txt"));
}

/* No room for the note that a packaged file is deleted: saying so is better than letting it come back. */
static void no_room_for_notes(void) {
    FAILS(remove("settings.cfg"), ENOSPC);
    CHECK(holds("settings.cfg", "old\n"));
    FAILS(unlink("data/level.txt"), ENOSPC);
    CHECK(holds("data/level.txt", "level\n"));
    FAILS(rename("settings.cfg", "kept.cfg"), ENOSPC);
    CHECK(holds("settings.cfg", "old\n"));
    CHECK(missing("kept.cfg"));
    FAILS(rename("data/level.txt", "copy.txt"), ENOSPC);
    CHECK(holds("data/level.txt", "level\n"));
    CHECK(missing("copy.txt"));
}

static void delete_fails(void) {
    FAILS(remove("settings.cfg"), ENOSPC);
    CHECK(holds("settings.cfg", "old\n"));
}

static void move_fails(void) {
    FAILS(rename("settings.cfg", "kept.cfg"), ENOSPC);
    CHECK(holds("settings.cfg", "old\n"));
}

/* Another thread reads the save while it is being replaced. */
extern void (*stand_in_before_rename)(const char *from, const char *to);
static _Thread_local int reading;
static pthread_t reader;
static char seen[64];

static void *read_save(void *unused) {
    (void)unused;
    reading = 1;
    snprintf(seen, sizeof seen, "%.63s", slurp("settings.cfg"));
    return NULL;
}

static void during_rename(const char *from, const char *to) {
    (void)to;
    size_t length = strlen(from);
    if (reading) usleep(300000); /* slow to put back what it took to be lost */
    else if (length > 4 && !strcmp(from + length - 4, ".tmp")) { /* the old save is out of the way */
        CHECK(pthread_create(&reader, NULL, read_save, NULL) == 0);
        usleep(100000);
    }
}

static void replace_while_reading(void) {
    stand_in_before_rename = during_rename;
    replace_save("settings.tmp");
    CHECK(pthread_join(reader, NULL) == 0);
    CHECK(!strcmp(seen, "old\n") || !strcmp(seen, "new\n"));
    CHECK(holds("settings.cfg", "new\n"));
}
#endif

int main(int argc, char **argv) {
    const char *scenario = argc > 1 ? argv[1] : "";
    if (!strcmp(scenario, "write")) write_files();
    else if (!strcmp(scenario, "again")) written_again();
    else if (!strcmp(scenario, "append")) append();
    else if (!strcmp(scenario, "folders")) folders();
    else if (!strcmp(scenario, "delete")) delete_files();
    else if (!strcmp(scenario, "still-deleted")) still_deleted();
    else if (!strcmp(scenario, "rename")) rename_files();
    else if (!strcmp(scenario, "low-level")) low_level();
    else if (!strcmp(scenario, "chdir")) change_folder();
    else if (!strcmp(scenario, "climb")) climb_out();
    else if (!strcmp(scenario, "empty")) empty_packaged();
#ifdef VFD_STAND_IN
    else if (!strcmp(scenario, "save-old")) put("settings.cfg", "w", "old\n");
    else if (!strcmp(scenario, "replace") && argc > 2) replace_save(argv[2]);
    else if (!strcmp(scenario, "survived") && argc > 3) save_survived(argv[2], argv[3]);
    else if (!strcmp(scenario, "stays-deleted")) stays_deleted();
    else if (!strcmp(scenario, "recase")) recase();
    else if (!strcmp(scenario, "recase-one")) {
        put("Hero.sav", "w", "hero");
    } else if (!strcmp(scenario, "recase-now")) CHECK(rename("Hero.sav", "hero.sav") == 0);
    else if (!strcmp(scenario, "recase-survived")) recase_survived();
    else if (!strcmp(scenario, "replace-while-reading")) replace_while_reading();
    else if (!strcmp(scenario, "delete-save")) delete_save();
    else if (!strcmp(scenario, "move-save")) move_save();
    else if (!strcmp(scenario, "not-back") && argc > 3) not_back(argv[2], !strcmp(argv[3], "moved"));
    else if (!strcmp(scenario, "remake-fails")) remake_fails();
    else if (!strcmp(scenario, "still-gone")) CHECK(missing("data/level.txt"));
    else if (!strcmp(scenario, "no-notes")) no_room_for_notes();
    else if (!strcmp(scenario, "delete-fails")) delete_fails();
    else if (!strcmp(scenario, "move-fails")) move_fails();
#endif
    else if (!strcmp(scenario, "rooted")) rooted();
#ifdef VFD_SDL
    else if (!strcmp(scenario, "pref")) preference_folder();
#endif
    else if (!strcmp(scenario, "elsewhere") && argc > 2) elsewhere(argv[2]);
    else if (!strcmp(scenario, "log")) {
        vfd_log("hello %d", 5);
        vfd_log("again");
    } else if (!strcmp(scenario, "log-then-stop")) {
        vfd_log("shown");
        _exit(0); /* as when the emulator is closed on a running game: nothing buffered gets out */
    } else {
        printf("unknown scenario\n");
        return 2;
    }
    return 0;
}
