/* Starts a drafted game with the options in settings.txt. SPDX-License-Identifier: MIT
 *
 * A PC game is often told how to start on its command line, such as "windowed", and a Vita game has none. The
 * draft links with -Wl,--wrap=main, so that the words after "arguments =" reach the game's main as if typed.
 * It also names a home folder, in the draft's own folder, for a game that looks for one.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "vitaforge_files.h"

#ifndef VFD_SETTINGS_PATH
#define VFD_SETTINGS_PATH "app0:vitaforge-settings.txt"
#endif
#define MAX_ARGUMENTS 32

int __real_main(int argc, char **argv);

static char line[1024];
static char *arguments[MAX_ARGUMENTS + 1];

/* Splits text where it stands. Quotes keep a word with spaces together. */
static int split(char *text, int count) {
    while (count < MAX_ARGUMENTS) {
        text += strspn(text, " \t\r\n");
        if (!*text || *text == '#') break;
        char *out = text;
        int quoted = 0;
        arguments[count++] = out;
        for (; *text && (quoted || !strchr(" \t\r\n", *text)); text++) {
            if (*text == '"') quoted = !quoted;
            else *out++ = *text;
        }
        int more = *text != 0;
        *out = 0;
        if (!more) break;
        text++;
    }
    return count;
}

int __wrap_main(int argc, char **argv) {
    static char name[] = "app0:eboot.bin";
    int count = 0;
    while (count < argc && count < MAX_ARGUMENTS && argv && argv[count]) {
        arguments[count] = argv[count];
        count++;
    }
    if (!count) arguments[count++] = name;
    if (!getenv("HOME")) setenv("HOME", vfd_home(), 1); /* where a Linux game keeps its saves */
    FILE *file = fopen(VFD_SETTINGS_PATH, "r");
    int found = 0;
    while (file && !found && fgets(line, sizeof line, file)) {
        char *text = line;
        if (!strncmp(text, "\xef\xbb\xbf", 3)) text += 3; /* Notepad's byte-order mark */
        text += strspn(text, " \t");
        if (strncasecmp(text, "arguments", 9)) continue;
        text += 9;
        text += strspn(text, " \t");
        if (*text != '=') continue;
        found = 1;
        int before = count;
        count = split(text + 1, count);
        for (int i = before; i < count; i++) vfd_log("VitaForge: started with the argument '%s'", arguments[i]);
    }
    if (file) fclose(file);
    arguments[count] = NULL;
    return __real_main(count, arguments);
}
