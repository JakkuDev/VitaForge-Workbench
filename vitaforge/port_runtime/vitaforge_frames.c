/* Added by a VitaForge draft build: keeps SDL from overwriting a frame that is still being drawn.
 *
 * SDL's Vita renderer (seen in 2.32.8) puts each frame's shapes in one of two blocks of memory, in turn, but lets
 * the graphics chip fall up to two frames behind. The third frame can then overwrite the shapes of the first, which
 * shows as a picture of mixed-up pieces for a moment, often when a new screen opens. So have the chip say when it
 * has read a frame's shapes, and wait for that before their memory is used again. A frame that is already read,
 * the usual case, costs no time.
 *
 * The build sends SDL's calls to sceGxmEndScene here (--wrap). SPDX-License-Identifier: MIT */
#include <psp2/gxm.h>
#include "vitaforge_frames.h"

int __real_sceGxmEndScene(SceGxmContext *context, const SceGxmNotification *vertex, const SceGxmNotification *fragment);

#define REGION_WORDS 512 /* the size of the area the chip can report in */

static int watching;       /* an SDL renderer exists */
static int block;          /* which of SDL's two blocks the frame being made uses */
static unsigned int count; /* a new number for each scene, so an old report is never taken for a new one */
static SceGxmNotification last[2]; /* the last scene that used each block */

int __wrap_sceGxmEndScene(SceGxmContext *context, const SceGxmNotification *vertex, const SceGxmNotification *fragment) {
    volatile unsigned int *region = watching && !vertex ? sceGxmGetNotificationRegion() : 0;
    if (!region) return __real_sceGxmEndScene(context, vertex, fragment);
    SceGxmNotification done = {region + REGION_WORDS - 2 + block, ++count};
    int result = __real_sceGxmEndScene(context, &done, fragment);
    if (result >= 0) last[block] = done;
    return result;
}

void vfd_frames_start(void) {
    watching = 1;
    block = 0;
    last[0].address = last[1].address = 0; /* an earlier renderer took its reports with it */
}

void vfd_frame_shown(void) {
    if (!watching) return;
    block = !block;
    if (last[block].address) sceGxmNotificationWait(&last[block]);
    last[block].address = 0;
}
