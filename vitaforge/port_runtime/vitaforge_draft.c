/* Added by a VitaForge draft build: optional helps for a game written for a PC, set in settings.txt.
 *
 *   screen = fit      The game keeps drawing at its own window size, off screen, and that picture is scaled to
 *                     fill the Vita's 960x544 screen without stretching. Nothing happens if the window already
 *                     fills the screen.
 *   controls = keys   The Vita's buttons and sticks do what settings.txt lists: type a key, click, turn the
 *                     mouse wheel, or move a pointer that is drawn over the game's picture.
 *   touch = click     Touching the screen clicks there. SDL does this by itself everywhere but on the Vita.
 *
 * The game's files are not changed: vitaforge_draft.h renames its SDL calls to the vfd_ functions below.
 * VitaForge replaces this file and the header when it writes the draft again; settings.txt is kept.
 * SPDX-License-Identifier: MIT */
#include <SDL.h>
#include <psp2/ctrl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "vitaforge_files.h"
#include "vitaforge_frames.h"

#ifndef VFD_SETTINGS_PATH
#define VFD_SETTINGS_PATH "app0:vitaforge-settings.txt"
#endif
#define SCREEN_W 960
#define SCREEN_H 544
#define STICK_PUSH 64 /* how far from the centre (128) a stick counts as pressed */
#define STICK_REST 24 /* how far from the centre a stick at rest may be, when it moves the pointer */
#define POINTER_TICK 16   /* ms between pointer steps */
#define POINTER_RAMP 600  /* ms of pushing until the pointer is at full speed */
#define POINTER_SPEED 140 /* pixels a second at full push, for each step of "pointer speed" */

/* SDL's own function for reporting a key, the one its Vita keyboard support uses. It keeps
 * SDL_GetKeyboardState and the key events in step. */
extern int SDL_SendKeyboardKey(Uint8 state, SDL_Scancode scancode);
/* And the ones its Vita mouse support uses. */
extern int SDL_SendMouseMotion(SDL_Window *window, Uint32 mouse, int relative, int x, int y);
extern int SDL_SendMouseButton(SDL_Window *window, Uint32 mouse, Uint8 state, Uint8 button);
extern int SDL_SendMouseWheel(SDL_Window *window, Uint32 mouse, float x, float y, SDL_MouseWheelDirection direction);

/* ---------------------------------------------------------------- settings */

enum {
    UP, DOWN, LEFT, RIGHT, CROSS, CIRCLE, SQUARE, TRIANGLE, L, R, START, SELECT,
    STICK_UP, STICK_DOWN, STICK_LEFT, STICK_RIGHT, RSTICK_UP, RSTICK_DOWN, RSTICK_LEFT, RSTICK_RIGHT, INPUTS
};
/* What an input can do: type a key (its SDL_Scancode), or one of these. */
enum {
    CLICK_LEFT = SDL_NUM_SCANCODES, CLICK_RIGHT, CLICK_MIDDLE, WHEEL_UP, WHEEL_DOWN,
    POINTER_UP, POINTER_DOWN, POINTER_LEFT, POINTER_RIGHT, ACTIONS
};
static const char *const mouse_actions[ACTIONS - SDL_NUM_SCANCODES] = {
    "Left click", "Right click", "Middle click", "Wheel up", "Wheel down",
    "Pointer up", "Pointer down", "Pointer left", "Pointer right",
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
    {"right stick up", "none", 0},
    {"right stick down", "none", 0},
    {"right stick left", "none", 0},
    {"right stick right", "none", 0},
};

static struct {
    int loaded, screen, keys, touch, speed;
    int map[INPUTS];
    int pointer; /* whether any input moves the pointer */
} settings;

static int action_named(const char *name) {
    for (int i = 0; i < ACTIONS - SDL_NUM_SCANCODES; i++)
        if (!strcasecmp(name, mouse_actions[i])) return SDL_NUM_SCANCODES + i;
    return SDL_GetScancodeFromName(name);
}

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
    if (!strcasecmp(name, "touch")) {
        if (!strcasecmp(value, "click") || !strcasecmp(value, "off")) settings.touch = !strcasecmp(value, "click");
        else vfd_log("VitaForge: touch is 'click' or 'off', not '%s'", value);
        return;
    }
    if (!strcasecmp(name, "pointer speed")) {
        int speed = atoi(value);
        if (speed >= 1 && speed <= 10) settings.speed = speed;
        else vfd_log("VitaForge: pointer speed is from 1 to 10, not '%s'", value);
        return;
    }
    for (int i = 0; i < INPUTS; i++) {
        if (strcasecmp(name, inputs[i].name)) continue;
        int action = action_named(value);
        if (action || !strcasecmp(value, "none")) settings.map[i] = action;
        else vfd_log("VitaForge: '%s' is not a key or mouse action, so %s keeps %s", value, name, inputs[i].key);
        return;
    }
    if (!strcasecmp(name, "memory")) return;    /* read when the game is built */
    if (!strcasecmp(name, "arguments")) return; /* read by vitaforge_args.c */
    vfd_log("VitaForge: unknown setting '%s'", name);
}

static void load_settings(void) {
    if (settings.loaded) return;
    settings.loaded = 1;
    settings.screen = settings.touch = 1;
    settings.speed = 5;
    for (int i = 0; i < INPUTS; i++) settings.map[i] = action_named(inputs[i].key);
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
    for (int i = 0; settings.keys && i < INPUTS; i++)
        if (settings.map[i] >= POINTER_UP) settings.pointer = 1;
    /* Without this hint SDL makes no clicks from touches on the Vita. A game that sets it itself has the last word. */
    if (settings.touch) SDL_SetHintWithPriority(SDL_HINT_VITA_TOUCH_MOUSE_DEVICE, "0", SDL_HINT_DEFAULT);
    vfd_log("VitaForge: screen = %s, controls = %s, touch = %s", settings.screen ? "fit" : "off",
            settings.keys ? "keys" : "off", settings.touch ? "click" : "off");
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

/* The pointer the sticks move, in pixels of the Vita's screen. */
static struct {
    float x, y;
    SDL_Cursor *blank; /* a cursor with nothing in it, made by a game that draws its own */
    int hidden;        /* that one is in use */
    int placed, shown;   /* shown: the sticks moved it last, not a finger */
    int sent_x, sent_y;  /* where SDL was last told the mouse is */
    int drawn, drawn_x, drawn_y;
    Uint32 presented;
} pointer;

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
    int fills = w == SCREEN_W && h == SCREEN_H;
    /* The pointer is drawn over the stand-in picture, so with a pointer a game that fills the screen has one too. */
    int wanted = w > 0 && h > 0 && (fills ? settings.pointer : settings.screen);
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
    if (event->type == SDL_FINGERDOWN && event->tfinger.touchId == 1) pointer.shown = 0; /* 1 is the front */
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
    pointer.presented = 0; /* nothing to show again until the game has drawn */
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
    if (renderer) {
        vfd_frames_start();
        adopt(window, renderer);
    }
    return renderer;
}

int vfd_CreateWindowAndRenderer(int w, int h, Uint32 flags, SDL_Window **window, SDL_Renderer **renderer) {
    load_settings();
    watch_pointer();
    int result = SDL_CreateWindowAndRenderer(w, h, flags, window, renderer);
    if (!result) {
        vfd_frames_start();
        adopt(*window, *renderer);
    }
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

static int pointer_visible(void) {
    return settings.pointer && pointer.shown && !pointer.hidden && SDL_ShowCursor(SDL_QUERY) == SDL_ENABLE;
}

SDL_Cursor *vfd_CreateCursor(const Uint8 *data, const Uint8 *mask, int w, int h, int hot_x, int hot_y) {
    SDL_Cursor *cursor = SDL_CreateCursor(data, mask, w, h, hot_x, hot_y);
    int bytes = (w + 7) / 8 * h, set = 0;
    for (int i = 0; cursor && i < bytes; i++) set |= data[i] | mask[i];
    if (cursor && !set) pointer.blank = cursor;
    return cursor;
}

void vfd_SetCursor(SDL_Cursor *cursor) {
    if (cursor) pointer.hidden = cursor == pointer.blank;
    SDL_SetCursor(cursor);
}

/* An arrow with a dark edge, its tip at the pointer. Call with the real screen as the target. */
static void draw_pointer(void) {
    enum { TALL = 22 };
    SDL_Rect edge[TALL], fill[TALL];
    int fills = 0, x = (int)pointer.x, y = (int)pointer.y;

    pointer.drawn = pointer_visible();
    pointer.drawn_x = x;
    pointer.drawn_y = y;
    if (!pointer.drawn) return;
    for (int row = 0; row < TALL; row++) { /* widens to the 16th row, then narrows back to the left edge */
        int wide = row < 16 ? row + 2 : (TALL - row) * 2;
        edge[row] = (SDL_Rect){x, y + row, wide, 1};
        if (row > 1 && row < TALL - 2 && wide > 4) fill[fills++] = (SDL_Rect){x + 2, y + row, wide - 4, 1};
    }
    SDL_SetRenderDrawColor(view.renderer, 0, 0, 0, 255);
    SDL_RenderFillRects(view.renderer, edge, TALL);
    SDL_SetRenderDrawColor(view.renderer, 255, 255, 255, 255);
    SDL_RenderFillRects(view.renderer, fill, fills);
}

void vfd_RenderPresent(SDL_Renderer *renderer) {
    pointer.presented = SDL_GetTicks();
    if (renderer != view.renderer || !view.screen || SDL_GetRenderTarget(renderer) != view.screen) {
        SDL_RenderPresent(renderer);
        vfd_frame_shown();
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
    draw_pointer();
    SDL_RenderPresent(renderer);
    vfd_frame_shown();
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

/* How far each input is pushed, from 0 to 1. */
static float push_of(int input, const SceCtrlData *pad) {
    int off;
    switch (input) {
    case STICK_UP: off = 128 - pad->ly; break;
    case STICK_DOWN: off = pad->ly - 128; break;
    case STICK_LEFT: off = 128 - pad->lx; break;
    case STICK_RIGHT: off = pad->lx - 128; break;
    case RSTICK_UP: off = 128 - pad->ry; break;
    case RSTICK_DOWN: off = pad->ry - 128; break;
    case RSTICK_LEFT: off = 128 - pad->rx; break;
    case RSTICK_RIGHT: off = pad->rx - 128; break;
    default: return (pad->buttons & inputs[input].button) != 0;
    }
    return off <= STICK_REST ? 0 : off >= 120 ? 1 : (float)(off - STICK_REST) / (120 - STICK_REST);
}

static float between(float v, float low, float high) { return v < low ? low : v > high ? high : v; }

/* Move the pointer as far as the time since the last step allows, and tell SDL. */
static void step_pointer(SDL_Window *window, const float *push) {
    static Uint32 last, moving; /* moving: for how long, in ms */
    Uint32 now = SDL_GetTicks(), passed = now - last;
    float right = push[POINTER_RIGHT] - push[POINTER_LEFT], down = push[POINTER_DOWN] - push[POINTER_UP];
    int w = 0, h = 0, x, y;

    SDL_GetWindowSize(window, &w, &h);
    if (w <= 0 || h <= 0) return;
    if (!pointer.placed) {
        pointer.placed = pointer.shown = 1;
        pointer.x = SCREEN_W / 2;
        pointer.y = SCREEN_H / 2;
    } else {
        SDL_GetMouseState(&x, &y); /* a finger or the game may have moved it */
        if (x != pointer.sent_x || y != pointer.sent_y) {
            pointer.x = ((float)x + 0.5f) * SCREEN_W / w;
            pointer.y = ((float)y + 0.5f) * SCREEN_H / h;
        }
    }
    if (right != 0 || down != 0) {
        float across = right < 0 ? -right : right, along = down < 0 ? -down : down;
        if (passed > 100) passed = 100; /* the first push after a pause, or a slow game */
        moving = moving + passed > POINTER_RAMP ? POINTER_RAMP : moving + passed;
        /* Speed grows with the square of the push, and over the first moments, so that small steps are easy with a
         * light push, and also with a button or a PC key, which is always a full one. */
        float step = (across > along ? across : along) * settings.speed * POINTER_SPEED * passed / 1000;
        step *= 0.2f + 0.8f * moving / POINTER_RAMP;
        pointer.x += right * step;
        pointer.y += down * step;
        pointer.shown = 1;
    } else {
        moving = 0;
    }
    SDL_Rect area = view.screen ? view.to : (SDL_Rect){0, 0, SCREEN_W, SCREEN_H};
    pointer.x = between(pointer.x, area.x, area.x + area.w - 1);
    pointer.y = between(pointer.y, area.y, area.y + area.h - 1);
    last = now;
    if (pointer.shown) { /* placed as SDL places a touch: move_pointer then finds the game's position */
        x = (int)(pointer.x * w / SCREEN_W);
        y = (int)(pointer.y * h / SCREEN_H);
        SDL_SendMouseMotion(window, 0, 0, x, y);
    }
    SDL_GetMouseState(&pointer.sent_x, &pointer.sent_y);
}

/* A game that waits for something to happen before it draws would leave the pointer where it was. */
static void refresh_pointer(Uint32 now) {
    if (!view.renderer || !view.screen || now - pointer.presented < 50) return;
    if (SDL_GetRenderTarget(view.renderer) != view.screen || !pointer.presented) return;
    int shown = pointer_visible();
    if (shown == pointer.drawn &&
        (!shown || ((int)pointer.x == pointer.drawn_x && (int)pointer.y == pointer.drawn_y))) return;
    vfd_RenderPresent(view.renderer);
}

static void use_buttons(void) {
    static int started;
    static Uint32 stepped;
    static Uint8 held[ACTIONS];
    Uint8 wanted[ACTIONS];
    float push[ACTIONS];
    SceCtrlData pad;

    load_settings();
    if (!settings.keys) return;
    if (!started) {
        sceCtrlSetSamplingMode(SCE_CTRL_MODE_ANALOG_WIDE);
        started = 1;
    }
    memset(&pad, 0, sizeof pad);
    if (sceCtrlPeekBufferPositive(0, &pad, 1) < 0) return;
    Uint32 now = SDL_GetTicks();
    SDL_Window *window = view.window ? view.window : SDL_GetKeyboardFocus();
    memset(wanted, 0, sizeof wanted);
    memset(push, 0, sizeof push);
    for (int i = 0; i < INPUTS; i++) {
        int action = settings.map[i];
        float amount = push_of(i, &pad);
        if (amount > push[action]) push[action] = amount; /* two inputs may do the same */
        if (amount > (i < STICK_UP ? 0 : (float)(STICK_PUSH - STICK_REST) / (120 - STICK_REST))) wanted[action] = 1;
    }
    if (settings.pointer && window && (!pointer.placed || now - stepped >= POINTER_TICK)) {
        step_pointer(window, push);
        stepped = now;
    }
    for (int i = 0; i < INPUTS; i++) {
        int action = settings.map[i];
        if (!action || action >= POINTER_UP || wanted[action] == held[action]) continue;
        Uint8 state = wanted[action] ? SDL_PRESSED : SDL_RELEASED;
        if (action < SDL_NUM_SCANCODES) {
            SDL_SendKeyboardKey(state, (SDL_Scancode)action);
        } else if (!window) {
            continue;
        } else if (action <= CLICK_MIDDLE) {
            const Uint8 button = action == CLICK_LEFT ? SDL_BUTTON_LEFT : action == CLICK_RIGHT ? SDL_BUTTON_RIGHT
                                                                                                : SDL_BUTTON_MIDDLE;
            pointer.shown = 1; /* after a touch, show where the button clicks */
            SDL_SendMouseButton(window, 0, state, button);
        } else if (wanted[action]) {
            SDL_SendMouseWheel(window, 0, 0, action == WHEEL_UP ? 1 : -1, SDL_MOUSEWHEEL_NORMAL);
        }
        held[action] = wanted[action];
    }
    if (settings.pointer) refresh_pointer(now);
}

void vfd_PumpEvents(void) {
    use_buttons();
    SDL_PumpEvents();
}

int vfd_PollEvent(SDL_Event *event) {
    use_buttons();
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

/* While the buttons are used here the game is told there is no controller, so one press is not read twice. */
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
