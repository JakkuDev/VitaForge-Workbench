/* Stand-in for the one SDL function vitaforge_files.c uses, for its PC test. */
#ifndef VFD_TEST_SDL_STDINC_H
#define VFD_TEST_SDL_STDINC_H
#include <string.h>
#define SDL_strdup strdup
char *SDL_GetPrefPath(const char *organisation, const char *application);
#endif
