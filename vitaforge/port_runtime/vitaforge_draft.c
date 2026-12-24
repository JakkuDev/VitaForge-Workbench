/* Added by a VitaForge draft build: two optional helps for a game written for a PC, set in settings.txt.
 *
 *   screen = fit      The game keeps drawing at its own window size, off screen, and that picture is scaled to
 *                     fill the Vita's 960x544 screen without stretching. Nothing happens if the window already
 *                     fills the screen.
 *   controls = keys   The Vita's buttons and left stick type keys, as a keyboard would.
 *
 * The game's files are not changed: vitaforge_draft.h renames its SDL calls to the vfd_ functions below.
 * VitaForge replaces this file and the header when it writes the draft again; settings.txt is kept.
 * SPDX-License-Identifier: MIT */
#include <SDL.h>
#include <psp2/ctrl.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>
#include "vitaforge_files.h"

#ifndef VFD_SETTINGS_PATH
#define VFD_SETTINGS_PATH "app0:vitaforge-settings.txt"
#endif
#define SCREEN_W 960
#define SCREEN_H 544
#define STICK_PUSH 64 /* how far from the centre (128) the left stick counts as pressed */

/* SDL's own function for reporting a key, the one its Vita keyboard support uses. It keeps
 * SDL_GetKeyboardState and the key events in step. */
extern int SDL_SendKeyboardKey(Uint8 state, SDL_Scancode scancode);

/* ---------------------------------------------------------------- settings */

enum {
    UP, DOWN, LEFT, RIGHT, CROSS, CIRCLE, SQUARE, TRIANGLE, L, R, START, SELECT,
    STICK_UP, STICK_DOWN, STICK_LEFT, STICK_RIGHT, INPUTS
};
static const struct {
    const char *name, *key;
    unsigned int button;
} inputs[INPUTS] = {
    {"up", "Up", SCE_CTRL_UP},
    {"down", "Down", SCE_CTRL_DOWN},
    {"left", "Left", SCE_CTRL_LEFT},
    {"right", "Right", SCE_CTRL_RIGHT},
    {"cross", "Space", SCE_CTRL_CROSS},
    {"circle", "Escape", SCE_CTRL_CIRCLE},
    {"square", "Left Ctrl", SCE_CTRL_SQUARE},
    {"triangle", "Left Alt", SCE_CTRL_TRIANGLE},
    {"l", "Left Shift", SCE_CTRL_LTRIGGER},
    {"r", "Tab", SCE_CTRL_RTRIGGER},
    {"start", "Return", SCE_CTRL_START},
    {"select", "P", SCE_CTRL_SELECT},
    {"stick up", "Up", 0},
    {"stick down", "Down", 0},
    {"stick left", "Left", 0},
    {"stick right", "Right", 0},
};

static struct {
    int loaded, screen, keys;
    SDL_Scancode map[INPUTS];
} settings;

static char *trimmed(char *text) {
    while (*text == ' ' || *text == '\t') text++;
    size_t length = strlen(text);
    while (length && strchr(" \t\r\n", text[length - 1])) text[--length] = 0;
    return text;
}

static void setting(const char *name, const char *value) {
    if (!strcasecmp(name, "screen")) {
        if (!strcasecmp(value, "fit") || !strcasecmp(value, "off")) settings.screen = !strcasecmp(value, "fit");
        else vfd_log("VitaForge: screen is 'fit' or 'off', not '%s'", value);
        return;
    }
    if (!strcasecmp(name, "controls")) {
        if (!strcasecmp(value, "keys") || !strcasecmp(value, "off")) settings.keys = !strcasecmp(value, "keys");
        else vfd_log("VitaForge: controls is 'keys' or 'off', not '%s'", value);
        return;
    }
    for (int i = 0; i < INPUTS; i++) {
        if (strcasecmp(name, inputs[i].name)) continue;
        SDL_Scancode code = SDL_GetScancodeFromName(value);
        if (code || !strcasecmp(value, "none")) settings.map[i] = code;
        else vfd_log("VitaForge: '%s' is not a key name, so %s keeps %s", value, name, inputs[i].key);
        return;
    }
    if (!strcasecmp(name, "memory")) return; /* read when the game is built */
    vfd_log("VitaForge: unknown setting '%s'", name);
}

static void load_settings(void) {
    if (settings.loaded) return;
    settings.loaded = 1;
    settings.screen = 1;
    for (int i = 0; i < INPUTS; i++) settings.map[i] = SDL_GetScancodeFromName(inputs[i].key);
    FILE *file = fopen(VFD_SETTINGS_PATH, "r");
    if (file) {
        char line[256];
        while (fgets(line, sizeof line, file)) {
            char *text = line;
            if (!strncmp(text, "\xef\xbb\xbf", 3)) text += 3; /* Notepad's byte-order mark */
            text = trimmed(text);
            if (*text == '#') continue;
            char *value = strchr(text, '=');
            if (!value) continue;
            *value++ = 0;
            char *comment = strstr(value, " #");
            if (comment) *comment = 0;
            setting(trimmed(text), trimmed(value));
        }
        fclose(file);
    }
    vfd_log("VitaForge: screen = %s, controls = %s", settings.screen ? "fit" : "off",
            settings.keys ? "keys" : "off");
}

/* ---------------------------------------------------------------- screen */

/* The picture the game draws into, standing in for its window. */
static struct {
    SDL_Window *window;
    SDL_Renderer *renderer;
    SDL_Texture *screen;
    int w, h;
    int logical_w, logical_h; /* what the game set with SDL_RenderSetLogicalSize */
    SDL_Rect to;              /* where the picture goes on the Vita's screen */
} view;

/* The drawing settings SDL forgets when the target changes. */
static struct {
    SDL_Rect viewport, clip;
    SDL_bool clipping;
    float sx, sy;
} kept;

static SDL_Rect fitted(int w, int h) {
    SDL_Rect to;
    if ((long long)w * SCREEN_H >= (long long)h * SCREEN_W) {
        to.w = SCREEN_W;
        to.h = (int)(((long long)h * SCREEN_W + w / 2) / w);
    } else {
        to.h = SCREEN_H;
        to.w = (int)(((long long)w * SCREEN_H + h / 2) / h);
    }
    to.x = (SCREEN_W - to.w) / 2;
    to.y = (SCREEN_H - to.h) / 2;
    return to;
}

static void keep(void) {
    SDL_RenderGetViewport(view.renderer, &kept.viewport);
    SDL_RenderGetClipRect(view.renderer, &kept.clip);
    kept.clipping = SDL_RenderIsClipEnabled(view.renderer);
    SDL_RenderGetScale(view.renderer, &kept.sx, &kept.sy);
}

/* Call with the game's picture as the target. */
static void put_back(void) {
    SDL_Rect now;
    if (view.logical_w) SDL_RenderSetLogicalSize(view.renderer, view.logical_w, view.logical_h);
    SDL_RenderSetScale(view.renderer, kept.sx, kept.sy);
    SDL_RenderGetViewport(view.renderer, &now);
    if (memcmp(&now, &kept.viewport, sizeof now)) SDL_RenderSetViewport(view.renderer, &kept.viewport);
    if (kept.clipping) SDL_RenderSetClipRect(view.renderer, &kept.clip);
}

/* Call with the real screen as the target. SDL turns touches into game positions using what is set there, so
 * leave it as a window of the game's size would be. */
static void window_state(int logical_w, int logical_h) {
    SDL_RenderSetClipRect(view.renderer, NULL);
    SDL_RenderSetLogicalSize(view.renderer, logical_w, logical_h); /* 0, 0 also resets viewport and scale */
}

static void drop_screen(void) {
    if (!view.screen) return;
    if (SDL_GetRenderTarget(view.renderer) == view.screen) {
        SDL_SetRenderTarget(view.renderer, NULL);
        if (view.logical_w) SDL_RenderSetLogicalSize(view.renderer, view.logical_w, view.logical_h);
    }
    SDL_DestroyTexture(view.screen);
    view.screen = NULL;
}

/* Make, resize or remove the stand-in picture to suit the window's size now. */
static void follow_window(void) {
    if (!view.renderer) return;
    int w = 0, h = 0;
    SDL_GetWindowSize(view.window, &w, &h);
    int wanted = settings.screen && w > 0 && h > 0 && !(w == SCREEN_W && h == SCREEN_H);
    if (view.screen && (!wanted || w != view.w || h != view.h)) drop_screen();
    if (!wanted || view.screen) return;
    view.screen = SDL_CreateTexture(view.renderer, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_TARGET, w, h);
    if (!view.screen) {
        vfd_log("VitaForge: the screen could not be scaled");
        return;
    }
    SDL_SetTextureBlendMode(view.screen, SDL_BLENDMODE_NONE);
    view.w = w;
    view.h = h;
    view.to = fitted(w, h);
    kept.viewport = (SDL_Rect){0, 0, w, h};
    kept.clipping = SDL_FALSE;
    kept.sx = kept.sy = 1.0f;
    if (!SDL_GetRenderTarget(view.renderer)) {
        window_state(view.logical_w, view.logical_h);
        if (!SDL_SetRenderTarget(view.renderer, view.screen)) {
            if (view.logical_w) SDL_RenderSetLogicalSize(view.renderer, view.logical_w, view.logical_h);
        }
    }
    vfd_log("VitaForge: the game's %dx%d picture is shown at %dx%d", w, h, view.to.w, view.to.h);
}

/* SDL places touches in the window as if it covered the screen: move them to where the picture is. */
static int within(long long v, int size) { return v < 0 ? 0 : v >= size ? size - 1 : (int)v; }
static int to_game_x(int x) { return within(((long long)x * SCREEN_W - (long long)view.to.x * view.w) / view.to.w, view.w); }
static int to_game_y(int y) { return within(((long long)y * SCREEN_H - (long long)view.to.y * view.h) / view.to.h, view.h); }
static float inside(float v) { return v < 0 ? 0 : v > 1 ? 1 : v; }

static int SDLCALL move_pointer(void *unused, SDL_Event *event) {
    (void)unused;
    if (!view.screen) return 1;
    switch (event->type) {
    case SDL_MOUSEMOTION:
        event->motion.x = to_game_x(event->motion.x);
        event->motion.y = to_game_y(event->motion.y);
        event->motion.xrel = event->motion.xrel * SCREEN_W / view.to.w;
        event->motion.yrel = event->motion.yrel * SCREEN_H / view.to.h;
        break;
    case SDL_MOUSEBUTTONDOWN:
    case SDL_MOUSEBUTTONUP:
        event->button.x = to_game_x(event->button.x);
        event->button.y = to_game_y(event->button.y);
        break;
    case SDL_FINGERDOWN:
    case SDL_FINGERUP:
    case SDL_FINGERMOTION:
        event->tfinger.x = inside((event->tfinger.x * SCREEN_W - view.to.x) / view.to.w);
        event->tfinger.y = inside((event->tfinger.y * SCREEN_H - view.to.y) / view.to.h);
        event->tfinger.dx = event->tfinger.dx * SCREEN_W / view.to.w;
        event->tfinger.dy = event->tfinger.dy * SCREEN_H / view.to.h;
        break;
    default:
        break;
    }
    return 1;
}

static void adopt(SDL_Window *window, SDL_Renderer *renderer) {
    SDL_RendererInfo info;
    /* SDL's software renderer cannot draw outside the window, so there the screen is left alone. */
    if (!SDL_GetRendererInfo(renderer, &info) && (info.flags & SDL_RENDERER_SOFTWARE)) {
        view.renderer = NULL;
        view.screen = NULL;
        return;
    }
    view.window = window;
    view.renderer = renderer;
    view.screen = NULL; /* any earlier picture went with its renderer */
    view.logical_w = view.logical_h = 0;
    follow_window();
}

/* Watchers run in the order added: this one must see touches before SDL's logical size does. */
static void watch_pointer(void) {
    SDL_DelEventWatch(move_pointer, NULL);
    SDL_AddEventWatch(move_pointer, NULL);
}

SDL_Renderer *vfd_CreateRenderer(SDL_Window *window, int index, Uint32 flags) {
    load_settings();
    watch_pointer();
    SDL_Renderer *renderer = SDL_CreateRenderer(window, index, flags);
    if (renderer) adopt(window, renderer);
    return renderer;
}

int vfd_CreateWindowAndRenderer(int w, int h, Uint32 flags, SDL_Window **window, SDL_Renderer **renderer) {
    load_settings();
    watch_pointer();
    int result = SDL_CreateWindowAndRenderer(w, h, flags, window, renderer);
    if (!result) adopt(*window, *renderer);
    return result;
}

void vfd_DestroyRenderer(SDL_Renderer *renderer) {
    if (renderer && renderer == view.renderer) {
        drop_screen();
        view.renderer = NULL;
    }
    SDL_DestroyRenderer(renderer);
}

void vfd_DestroyWindow(SDL_Window *window) {
    if (window && window == view.window) {
        drop_screen();
        view.renderer = NULL;
        view.window = NULL;
    }
    SDL_DestroyWindow(window);
}

void vfd_SetWindowSize(SDL_Window *window, int w, int h) {
    SDL_SetWindowSize(window, w, h);
    if (window == view.window) follow_window();
}

int vfd_SetWindowFullscreen(SDL_Window *window, Uint32 flags) {
    int result = SDL_SetWindowFullscreen(window, flags);
    if (window == view.window) follow_window();
    return result;
}

int vfd_SetRenderTarget(SDL_Renderer *renderer, SDL_Texture *texture) {
    if (renderer != view.renderer || !view.screen) return SDL_SetRenderTarget(renderer, texture);
    SDL_Texture *now = SDL_GetRenderTarget(renderer);
    SDL_Texture *next = texture ? texture : view.screen;
    if (next == now) return 0;
    if (now == view.screen) keep();
    int result = SDL_SetRenderTarget(renderer, next);
    if (!result && next == view.screen) put_back();
    return result;
}

/* Destroying the current target sends SDL back to the real screen: go back to the game's picture instead. */
void vfd_DestroyTexture(SDL_Texture *texture) {
    if (texture && view.renderer && view.screen && SDL_GetRenderTarget(view.renderer) == texture)
        vfd_SetRenderTarget(view.renderer, NULL);
    SDL_DestroyTexture(texture);
}

SDL_Texture *vfd_GetRenderTarget(SDL_Renderer *renderer) {
    SDL_Texture *target = SDL_GetRenderTarget(renderer);
    return view.screen && renderer == view.renderer && target == view.screen ? NULL : target;
}

void vfd_RenderPresent(SDL_Renderer *renderer) {
    if (renderer != view.renderer || !view.screen || SDL_GetRenderTarget(renderer) != view.screen) {
        SDL_RenderPresent(renderer);
        return;
    }
    const SDL_Rect all = {0, 0, SCREEN_W, SCREEN_H};
    Uint8 r, g, b, a;
    keep();
    SDL_GetRenderDrawColor(renderer, &r, &g, &b, &a);
    SDL_SetRenderTarget(renderer, NULL);
    window_state(0, 0);
    SDL_RenderSetViewport(renderer, &all); /* the real screen, whatever size the window claims to be */
    SDL_SetRenderDrawColor(renderer, 0, 0, 0, 255);
    SDL_RenderClear(renderer);
    SDL_RenderCopy(renderer, view.screen, NULL, &view.to);
    SDL_RenderPresent(renderer);
    SDL_SetRenderDrawColor(renderer, r, g, b, a);
    window_state(view.logical_w, view.logical_h);
    SDL_SetRenderTarget(renderer, view.screen);
    put_back();
}

/* Is the game drawing to what it takes to be its window? */
static int on_window(SDL_Renderer *renderer) {
    return renderer == view.renderer && (!view.screen || SDL_GetRenderTarget(renderer) == view.screen);
}

int vfd_RenderSetLogicalSize(SDL_Renderer *renderer, int w, int h) {
    if (!on_window(renderer)) return SDL_RenderSetLogicalSize(renderer, w, h);
    view.logical_w = w && h ? w : 0;
    view.logical_h = w && h ? h : 0;
    if (view.screen) {
        keep();
        SDL_SetRenderTarget(renderer, NULL);
        window_state(w, h);
        SDL_SetRenderTarget(renderer, view.screen);
        SDL_RenderSetScale(renderer, kept.sx, kept.sy); /* the clip area is kept, as SDL does */
        if (kept.clipping) SDL_RenderSetClipRect(renderer, &kept.clip);
    }
    return SDL_RenderSetLogicalSize(renderer, w, h);
}

void vfd_RenderGetLogicalSize(SDL_Renderer *renderer, int *w, int *h) {
    if (view.screen && on_window(renderer)) { /* SDL would report the stand-in's size */
        if (w) *w = view.logical_w;
        if (h) *h = view.logical_h;
        return;
    }
    SDL_RenderGetLogicalSize(renderer, w, h);
}

Uint32 vfd_GetMouseState(int *x, int *y) {
    int wx = 0, wy = 0;
    Uint32 state = SDL_GetMouseState(&wx, &wy);
    if (x) *x = view.screen ? to_game_x(wx) : wx;
    if (y) *y = view.screen ? to_game_y(wy) : wy;
    return state;
}

/* ---------------------------------------------------------------- buttons */

static void type_keys(void) {
    static int started;
    static Uint8 held[SDL_NUM_SCANCODES];
    Uint8 wanted[SDL_NUM_SCANCODES];
    SceCtrlData pad;

    load_settings();
    if (!settings.keys) return;
    if (!started) {
        sceCtrlSetSamplingMode(SCE_CTRL_MODE_ANALOG_WIDE);
        started = 1;
    }
    memset(&pad, 0, sizeof pad);
    if (sceCtrlPeekBufferPositive(0, &pad, 1) < 0) return;
    int pushed[INPUTS] = {0};
    for (int i = 0; i < INPUTS; i++) pushed[i] = (pad.buttons & inputs[i].button) != 0;
    pushed[STICK_UP] = pad.ly < 128 - STICK_PUSH;
    pushed[STICK_DOWN] = pad.ly > 128 + STICK_PUSH;
    pushed[STICK_LEFT] = pad.lx < 128 - STICK_PUSH;
    pushed[STICK_RIGHT] = pad.lx > 128 + STICK_PUSH;
    memset(wanted, 0, sizeof wanted);
    for (int i = 0; i < INPUTS; i++)
        if (pushed[i]) wanted[settings.map[i]] = 1; /* two inputs may share a key */
    for (int i = 0; i < INPUTS; i++) {
        SDL_Scancode code = settings.map[i];
        if (!code || wanted[code] == held[code]) continue;
        SDL_SendKeyboardKey(wanted[code] ? SDL_PRESSED : SDL_RELEASED, code);
        held[code] = wanted[code];
    }
}

void vfd_PumpEvents(void) {
    type_keys();
    SDL_PumpEvents();
}

int vfd_PollEvent(SDL_Event *event) {
    type_keys();
    return SDL_PollEvent(event);
}

/* SDL's own waiting would never look at the pad, so wait here. */
int vfd_WaitEventTimeout(SDL_Event *event, int timeout) {
    load_settings();
    if (!settings.keys) return SDL_WaitEventTimeout(event, timeout);
    Uint32 started = SDL_GetTicks();
    for (;;) {
        if (vfd_PollEvent(event)) return 1;
        if (timeout >= 0 && SDL_GetTicks() - started >= (Uint32)timeout) return 0;
        SDL_Delay(5);
    }
}

int vfd_WaitEvent(SDL_Event *event) {
    load_settings();
    return settings.keys ? vfd_WaitEventTimeout(event, -1) : SDL_WaitEvent(event);
}

/* While the buttons type keys the game is told there is no controller, so one press is not read twice. */
int vfd_NumJoysticks(void) {
    load_settings();
    return settings.keys ? 0 : SDL_NumJoysticks();
}

SDL_Joystick *vfd_JoystickOpen(int index) {
    load_settings();
    return settings.keys ? NULL : SDL_JoystickOpen(index);
}

SDL_bool vfd_IsGameController(int index) {
    load_settings();
    return settings.keys ? SDL_FALSE : SDL_IsGameController(index);
}

SDL_GameController *vfd_GameControllerOpen(int index) {
    load_settings();
    return settings.keys ? NULL : SDL_GameControllerOpen(index);
}
