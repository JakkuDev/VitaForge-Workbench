/* Test double for the parts of <psp2/ctrl.h> the draft's added code uses. Values match VitaSDK. */
#ifndef FAKE_PSP2_CTRL_H
#define FAKE_PSP2_CTRL_H
#define SCE_CTRL_SELECT 0x00000001
#define SCE_CTRL_START 0x00000008
#define SCE_CTRL_UP 0x00000010
#define SCE_CTRL_RIGHT 0x00000020
#define SCE_CTRL_DOWN 0x00000040
#define SCE_CTRL_LEFT 0x00000080
#define SCE_CTRL_LTRIGGER 0x00000100
#define SCE_CTRL_RTRIGGER 0x00000200
#define SCE_CTRL_TRIANGLE 0x00001000
#define SCE_CTRL_CIRCLE 0x00002000
#define SCE_CTRL_CROSS 0x00004000
#define SCE_CTRL_SQUARE 0x00008000
#define SCE_CTRL_MODE_ANALOG_WIDE 2
typedef struct SceCtrlData { unsigned long long timeStamp; unsigned int buttons; unsigned char lx, ly, rx, ry; } SceCtrlData;
int sceCtrlSetSamplingMode(int mode);
int sceCtrlPeekBufferPositive(int port, SceCtrlData *data, int count);
#endif
