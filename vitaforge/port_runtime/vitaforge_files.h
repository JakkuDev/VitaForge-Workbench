/* What VitaForge's other added code uses from vitaforge_files.c. SPDX-License-Identifier: MIT */
#ifndef VITAFORGE_FILES_H
#define VITAFORGE_FILES_H

/* One line to the draft's own log, not the ux0:data/SDL_Log.txt that every SDL game shares. */
void vfd_log(const char *format, ...) __attribute__((format(printf, 1, 2)));

/* The folder that stands for the player's home folder, made if it is not there. */
const char *vfd_home(void);

#endif
