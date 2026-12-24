/* What VitaForge's other added code uses from vitaforge_files.c. SPDX-License-Identifier: MIT */
#ifndef VITAFORGE_FILES_H
#define VITAFORGE_FILES_H

/* One line to the draft's own log, not the ux0:data/SDL_Log.txt that every SDL game shares. */
void vfd_log(const char *format, ...) __attribute__((format(printf, 1, 2)));

#endif
