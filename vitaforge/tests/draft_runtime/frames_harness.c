/* Runs vitaforge_frames.c against a graphics chip that only reads a frame's shapes when it is waited for.
 * SDL's side is played here: two blocks of memory in turn, one for each frame. */
#include <stdio.h>
#include <string.h>
#include <psp2/gxm.h>
#include "../../port_runtime/vitaforge_frames.h"

int __wrap_sceGxmEndScene(SceGxmContext *context, const SceGxmNotification *vertex, const SceGxmNotification *fragment);

#define CHECK(true_) do { if (!(true_)) { printf("line %d: %s\n", __LINE__, #true_); return 1; } } while (0)

static unsigned int region[512];
static struct { SceGxmNotification done; int block; } queue[64];
static int queued, waits, stuck, fails, plain;

static void chip_reads_one(void) {
    if (queue[0].done.address) *queue[0].done.address = queue[0].done.value;
    memmove(queue, queue + 1, --queued * sizeof *queue);
}

volatile unsigned int *sceGxmGetNotificationRegion(void) { return region; }

int sceGxmNotificationWait(const SceGxmNotification *wanted) {
    waits++;
    while (*wanted->address != wanted->value) {
        if (!queued) return stuck = 1; /* the real call would never return */
        chip_reads_one();
    }
    return 0;
}

static int sdl_block;

int __real_sceGxmEndScene(SceGxmContext *context, const SceGxmNotification *vertex, const SceGxmNotification *fragment) {
    (void)context;
    (void)fragment;
    if (fails) return -1;
    if (!vertex) plain++;
    queue[queued].done = vertex ? *vertex : (SceGxmNotification){0, 0};
    queue[queued++].block = sdl_block;
    return 0;
}

static int unread(int block) {
    int found = 0;
    for (int i = 0; i < queued; i++) found += queue[i].block == block;
    return found;
}

static void frame(int scenes) {
    while (scenes--) __wrap_sceGxmEndScene(0, 0, 0);
    sdl_block = !sdl_block;
    vfd_frame_shown();
}

static void renderer(void) {
    memset(region, 0, sizeof region);
    queued = sdl_block = 0;
    vfd_frames_start();
}

int main(void) {
    /* Without an SDL renderer nothing is changed or waited for. */
    frame(1);
    CHECK(plain == 1 && waits == 0);

    renderer();
    for (int i = 0; i < 20; i++) {
        frame(1 + i % 3);
        CHECK(!stuck);
        CHECK(unread(sdl_block) == 0);              /* the memory about to be reused has been read */
        CHECK(i == 0 || unread(!sdl_block) > 0);    /* and the newest frame was not waited for */
    }
    CHECK(plain == 1);

    /* A frame that draws nothing, or whose scene was refused, must not be waited for. */
    frame(0); frame(0); frame(0);
    fails = 1; frame(1); frame(1); frame(1); fails = 0;
    CHECK(!stuck);
    frame(1); frame(1); frame(1);
    CHECK(!stuck && unread(sdl_block) == 0);

    /* A new renderer starts afresh: the old one's reports never come. */
    renderer();
    frame(1); frame(1); frame(1);
    CHECK(!stuck && unread(sdl_block) == 0);
    return 0;
}
