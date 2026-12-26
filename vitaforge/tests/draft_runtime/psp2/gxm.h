/* Test double for the parts of <psp2/gxm.h> the draft's added code uses. */
#ifndef FAKE_PSP2_GXM_H
#define FAKE_PSP2_GXM_H
typedef struct SceGxmContext SceGxmContext;
typedef struct SceGxmNotification { volatile unsigned int *address; unsigned int value; } SceGxmNotification;
volatile unsigned int *sceGxmGetNotificationRegion(void);
int sceGxmNotificationWait(const SceGxmNotification *notification);
#endif
