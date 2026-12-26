/* Test double for the parts of SDL 2 the draft's added code uses. Names, signatures and values are SDL's. */
#ifndef FAKE_SDL_H
#define FAKE_SDL_H
#include <stddef.h>
typedef unsigned char Uint8;
typedef unsigned int Uint32;
typedef enum { SDL_FALSE = 0, SDL_TRUE = 1 } SDL_bool;
typedef int SDL_Scancode;
typedef long long SDL_TouchID;
#define SDL_NUM_SCANCODES 512
#define SDL_SCANCODE_UNKNOWN 0
#define SDL_SCANCODE_P 19
#define SDL_SCANCODE_RETURN 40
#define SDL_SCANCODE_ESCAPE 41
#define SDL_SCANCODE_TAB 43
#define SDL_SCANCODE_SPACE 44
#define SDL_SCANCODE_RIGHT 79
#define SDL_SCANCODE_LEFT 80
#define SDL_SCANCODE_DOWN 81
#define SDL_SCANCODE_UP 82
#define SDL_SCANCODE_LCTRL 224
#define SDL_SCANCODE_LSHIFT 225
#define SDL_SCANCODE_LALT 226
#define SDL_PRESSED 1
#define SDL_RELEASED 0
#define SDL_PIXELFORMAT_ABGR8888 376840196u
#define SDL_TEXTUREACCESS_TARGET 2
#define SDL_BLENDMODE_NONE 0
#define SDL_WINDOW_FULLSCREEN_DESKTOP 0x1001u
#define SDL_RENDERER_SOFTWARE 1u
typedef struct SDL_RendererInfo { Uint32 flags; } SDL_RendererInfo;
#define SDL_MOUSEMOTION 0x400
#define SDL_MOUSEBUTTONDOWN 0x401
#define SDL_MOUSEBUTTONUP 0x402
#define SDL_FINGERDOWN 0x700
#define SDL_FINGERUP 0x701
#define SDL_FINGERMOTION 0x702
#define SDLCALL
typedef struct SDL_Window SDL_Window;
typedef struct SDL_Renderer SDL_Renderer;
typedef struct SDL_Texture SDL_Texture;
typedef struct SDL_Joystick SDL_Joystick;
typedef struct SDL_GameController SDL_GameController;
typedef struct SDL_Rect { int x, y, w, h; } SDL_Rect;
typedef union SDL_Event {
    Uint32 type;
    struct { Uint32 type; int x, y, xrel, yrel; } motion;
    struct { Uint32 type; int x, y; } button;
    struct { Uint32 type; SDL_TouchID touchId; float x, y, dx, dy; } tfinger;
} SDL_Event;
typedef int (SDLCALL *SDL_EventFilter)(void *userdata, SDL_Event *event);

SDL_Renderer *SDL_CreateRenderer(SDL_Window *window, int index, Uint32 flags);
int SDL_CreateWindowAndRenderer(int w, int h, Uint32 flags, SDL_Window **window, SDL_Renderer **renderer);
void SDL_DestroyRenderer(SDL_Renderer *renderer);
int SDL_GetRendererInfo(SDL_Renderer *renderer, SDL_RendererInfo *info);
void SDL_DestroyWindow(SDL_Window *window);
void SDL_GetWindowSize(SDL_Window *window, int *w, int *h);
void SDL_SetWindowSize(SDL_Window *window, int w, int h);
int SDL_SetWindowFullscreen(SDL_Window *window, Uint32 flags);
SDL_Texture *SDL_CreateTexture(SDL_Renderer *renderer, Uint32 format, int access, int w, int h);
void SDL_DestroyTexture(SDL_Texture *texture);
int SDL_SetTextureBlendMode(SDL_Texture *texture, int mode);
int SDL_SetRenderTarget(SDL_Renderer *renderer, SDL_Texture *texture);
SDL_Texture *SDL_GetRenderTarget(SDL_Renderer *renderer);
int SDL_RenderClear(SDL_Renderer *renderer);
int SDL_RenderCopy(SDL_Renderer *renderer, SDL_Texture *texture, const SDL_Rect *source, const SDL_Rect *target);
int SDL_RenderFillRects(SDL_Renderer *renderer, const SDL_Rect *rects, int count);
void SDL_RenderPresent(SDL_Renderer *renderer);
int SDL_SetRenderDrawColor(SDL_Renderer *renderer, Uint8 r, Uint8 g, Uint8 b, Uint8 a);
int SDL_GetRenderDrawColor(SDL_Renderer *renderer, Uint8 *r, Uint8 *g, Uint8 *b, Uint8 *a);
int SDL_RenderSetViewport(SDL_Renderer *renderer, const SDL_Rect *rect);
void SDL_RenderGetViewport(SDL_Renderer *renderer, SDL_Rect *rect);
int SDL_RenderSetClipRect(SDL_Renderer *renderer, const SDL_Rect *rect);
void SDL_RenderGetClipRect(SDL_Renderer *renderer, SDL_Rect *rect);
SDL_bool SDL_RenderIsClipEnabled(SDL_Renderer *renderer);
int SDL_RenderSetScale(SDL_Renderer *renderer, float x, float y);
void SDL_RenderGetScale(SDL_Renderer *renderer, float *x, float *y);
int SDL_RenderSetLogicalSize(SDL_Renderer *renderer, int w, int h);
void SDL_RenderGetLogicalSize(SDL_Renderer *renderer, int *w, int *h);
Uint32 SDL_GetMouseState(int *x, int *y);
#define SDL_BUTTON_LEFT 1
#define SDL_BUTTON_MIDDLE 2
#define SDL_BUTTON_RIGHT 3
typedef enum { SDL_MOUSEWHEEL_NORMAL, SDL_MOUSEWHEEL_FLIPPED } SDL_MouseWheelDirection;
#define SDL_QUERY -1
#define SDL_ENABLE 1
int SDL_ShowCursor(int toggle);
typedef struct SDL_Cursor SDL_Cursor;
SDL_Cursor *SDL_CreateCursor(const Uint8 *data, const Uint8 *mask, int w, int h, int hot_x, int hot_y);
void SDL_SetCursor(SDL_Cursor *cursor);
SDL_Window *SDL_GetKeyboardFocus(void);
#define SDL_HINT_VITA_TOUCH_MOUSE_DEVICE "SDL_HINT_VITA_TOUCH_MOUSE_DEVICE"
typedef enum { SDL_HINT_DEFAULT, SDL_HINT_NORMAL, SDL_HINT_OVERRIDE } SDL_HintPriority;
SDL_bool SDL_SetHintWithPriority(const char *name, const char *value, SDL_HintPriority priority);
int SDL_PollEvent(SDL_Event *event);
int SDL_WaitEvent(SDL_Event *event);
int SDL_WaitEventTimeout(SDL_Event *event, int timeout);
void SDL_PumpEvents(void);
void SDL_AddEventWatch(SDL_EventFilter filter, void *userdata);
void SDL_DelEventWatch(SDL_EventFilter filter, void *userdata);
int SDL_NumJoysticks(void);
SDL_Joystick *SDL_JoystickOpen(int index);
SDL_GameController *SDL_GameControllerOpen(int index);
SDL_bool SDL_IsGameController(int index);
SDL_Scancode SDL_GetScancodeFromName(const char *name);
Uint32 SDL_GetTicks(void);
void SDL_Delay(Uint32 ms);
#endif
