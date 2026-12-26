/* Runs one scenario against the draft's added code with fake SDL and pad functions.
 * Usage: harness <scenario>. The settings file the code reads is ./settings.txt. */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include "SDL.h"
#include <psp2/ctrl.h>

#define CHECK(condition) do { if (!(condition)) { printf("line %d: %s\n", __LINE__, #condition); exit(1); } } while (0)

/* What the added code offers in place of SDL's functions. */
SDL_Renderer *vfd_CreateRenderer(SDL_Window *, int, Uint32);
void vfd_DestroyRenderer(SDL_Renderer *);
void vfd_DestroyWindow(SDL_Window *);
void vfd_SetWindowSize(SDL_Window *, int, int);
int vfd_SetWindowFullscreen(SDL_Window *, Uint32);
int vfd_SetRenderTarget(SDL_Renderer *, SDL_Texture *);
SDL_Texture *vfd_GetRenderTarget(SDL_Renderer *);
void vfd_DestroyTexture(SDL_Texture *);
void vfd_RenderPresent(SDL_Renderer *);
int vfd_RenderSetLogicalSize(SDL_Renderer *, int, int);
void vfd_RenderGetLogicalSize(SDL_Renderer *, int *, int *);
Uint32 vfd_GetMouseState(int *, int *);
int vfd_PollEvent(SDL_Event *);
SDL_Cursor *vfd_CreateCursor(const Uint8 *, const Uint8 *, int, int, int, int);
void vfd_SetCursor(SDL_Cursor *);
int vfd_WaitEventTimeout(SDL_Event *, int);
void vfd_PumpEvents(void);
int vfd_NumJoysticks(void);
SDL_Joystick *vfd_JoystickOpen(int);
SDL_GameController *vfd_GameControllerOpen(int);
SDL_bool vfd_IsGameController(int);

/* ------------------------------------------------ fake SDL
 * It follows SDL 2.32.8's rules where the added code depends on them: viewports and clip areas are kept in
 * pixels, a logical size letterboxes, each target has its own state, the window's state is used to convert
 * touches and mouse events even while a texture is the target, resizing the window resets it, and destroying
 * the current target goes back to the window. */
struct SDL_Window { int w, h; };
struct SDL_Texture { int w, h, live; };
typedef struct { double x, y, w, h; } Area;
typedef struct { Area viewport, clip; SDL_bool clipping; float sx, sy; int lw, lh; } State;
struct SDL_Renderer { SDL_Window *window; SDL_Texture *target; State now, backup; Uint8 color[4]; Uint32 flags; };

static SDL_Window window;
static SDL_Renderer renderer;
static SDL_Texture textures[32];
static int made, presented, cleared;
static struct { SDL_Texture *texture, *target; SDL_Rect to, viewport; } copy;
static Uint8 clear_color[4];

static SDL_EventFilter watchers[4];
static int watching;
void SDL_DelEventWatch(SDL_EventFilter f, void *u) {
    (void)u;
    int kept = 0;
    for (int i = 0; i < watching; i++) if (watchers[i] != f) watchers[kept++] = watchers[i];
    watching = kept;
}
void SDL_AddEventWatch(SDL_EventFilter f, void *u) { (void)u; CHECK(watching < 4); watchers[watching++] = f; }
static void dispatch(SDL_Event *e) { for (int i = 0; i < watching; i++) watchers[i](NULL, e); }

static int down(double v) { int i = (int)v; return i > v ? i - 1 : i; }
static SDL_Rect in_units(Area a, float sx, float sy) {
    SDL_Rect r = {down(a.x / sx), down(a.y / sy), down(a.w / sx), down(a.h / sy)};
    return r;
}
static Area in_pixels(const SDL_Rect *r, float sx, float sy) {
    Area a = {(double)r->x * sx, (double)r->y * sy, (double)r->w * sx, (double)r->h * sy};
    return a;
}
static void output_size(SDL_Renderer *r, int *w, int *h) {
    *w = r->target ? r->target->w : r->window->w;
    *h = r->target ? r->target->h : r->window->h;
}

static float fraction(float v, double start, double size) {
    return v <= start ? 0 : v >= start + size ? 1 : (float)((v - start) / size);
}
/* SDL's renderer's own watcher. */
static int SDLCALL renderer_watch(void *unused, SDL_Event *e) {
    (void)unused;
    State *s = renderer.target ? &renderer.backup : &renderer.now;
    if (e->type == SDL_MOUSEMOTION && s->lw) {
        e->motion.x = (int)((e->motion.x - (int)s->viewport.x) / s->sx);
        e->motion.y = (int)((e->motion.y - (int)s->viewport.y) / s->sy);
        e->motion.xrel = (int)(e->motion.xrel / s->sx);
        e->motion.yrel = (int)(e->motion.yrel / s->sy);
    } else if ((e->type == SDL_MOUSEBUTTONDOWN || e->type == SDL_MOUSEBUTTONUP) && s->lw) {
        e->button.x = (int)((e->button.x - (int)s->viewport.x) / s->sx);
        e->button.y = (int)((e->button.y - (int)s->viewport.y) / s->sy);
    } else if (e->type == SDL_FINGERDOWN || e->type == SDL_FINGERUP || e->type == SDL_FINGERMOTION) {
        double w = renderer.window->w, h = renderer.window->h;
        e->tfinger.x = fraction(e->tfinger.x, (float)s->viewport.x / w, (float)s->viewport.w / w);
        e->tfinger.y = fraction(e->tfinger.y, (float)s->viewport.y / h, (float)s->viewport.h / h);
    }
    return 0;
}

static State fresh(int w, int h) { State s = {{0, 0, w, h}, {0, 0, 0, 0}, SDL_FALSE, 1, 1, 0, 0}; return s; }
SDL_Renderer *SDL_CreateRenderer(SDL_Window *w, int index, Uint32 flags) {
    (void)index;
    memset(&renderer, 0, sizeof renderer);
    renderer.flags = flags;
    renderer.window = w;
    renderer.now = fresh(w->w, w->h);
    SDL_DelEventWatch(renderer_watch, NULL);
    SDL_AddEventWatch(renderer_watch, NULL);
    return &renderer;
}
int SDL_CreateWindowAndRenderer(int w, int h, Uint32 flags, SDL_Window **out_w, SDL_Renderer **out_r) {
    window.w = w; window.h = h;
    *out_w = &window; *out_r = SDL_CreateRenderer(&window, -1, flags);
    return 0;
}
void SDL_DestroyRenderer(SDL_Renderer *r) { (void)r; SDL_DelEventWatch(renderer_watch, NULL); }
int SDL_GetRendererInfo(SDL_Renderer *r, SDL_RendererInfo *info) { info->flags = r->flags; return 0; }
void SDL_DestroyWindow(SDL_Window *w) { (void)w; SDL_DelEventWatch(renderer_watch, NULL); }
void SDL_GetWindowSize(SDL_Window *w, int *x, int *y) { *x = w->w; *y = w->h; }

SDL_Texture *SDL_CreateTexture(SDL_Renderer *r, Uint32 format, int access, int w, int h) {
    (void)r; (void)format;
    CHECK(access == SDL_TEXTUREACCESS_TARGET);
    textures[made].w = w; textures[made].h = h; textures[made].live = 1;
    return &textures[made++];
}
int SDL_SetTextureBlendMode(SDL_Texture *t, int mode) { (void)t; (void)mode; return 0; }
int SDL_SetRenderTarget(SDL_Renderer *r, SDL_Texture *t) {
    if (t == r->target) return 0;
    CHECK(!t || t->live);
    if (t && !r->target) r->backup = r->now;
    r->target = t;
    if (t) { r->now = fresh(t->w, t->h); r->now.lw = t->w; r->now.lh = t->h; }
    else r->now = r->backup;
    return 0;
}
SDL_Texture *SDL_GetRenderTarget(SDL_Renderer *r) { return r->target; }
void SDL_DestroyTexture(SDL_Texture *t) {
    if (renderer.target == t) SDL_SetRenderTarget(&renderer, NULL);
    t->live = 0;
}
int SDL_RenderClear(SDL_Renderer *r) { cleared++; memcpy(clear_color, r->color, 4); return 0; }
int SDL_RenderCopy(SDL_Renderer *r, SDL_Texture *t, const SDL_Rect *source, const SDL_Rect *to) {
    (void)source;
    const State *s = &r->now;
    SDL_Rect pixels = {(int)(s->viewport.x + to->x * s->sx), (int)(s->viewport.y + to->y * s->sy),
                       (int)(to->w * s->sx), (int)(to->h * s->sy)};
    SDL_Rect viewport = {(int)s->viewport.x, (int)s->viewport.y, (int)s->viewport.w, (int)s->viewport.h};
    copy.texture = t; copy.target = r->target; copy.to = pixels; copy.viewport = viewport;
    return 0;
}
static SDL_Rect arrow;
static int arrows;
int SDL_RenderFillRects(SDL_Renderer *r, const SDL_Rect *rects, int count) {
    CHECK(!r->target && count > 0);
    if (r->color[0] == 0) { arrow = rects[0]; arrows++; }
    return 0;
}
void SDL_RenderPresent(SDL_Renderer *r) { (void)r; presented++; }
/* vitaforge_frames.c has its own harness. Here, only that it is told about each frame. */
static int watched, frames_told;
void vfd_frames_start(void) { watched = 1; }
void vfd_frame_shown(void) {
    if (!watched || ++frames_told != presented) { printf("a frame was shown without being reported\n"); exit(1); }
}
int SDL_SetRenderDrawColor(SDL_Renderer *r, Uint8 a, Uint8 b, Uint8 c, Uint8 d) {
    r->color[0] = a; r->color[1] = b; r->color[2] = c; r->color[3] = d; return 0;
}
int SDL_GetRenderDrawColor(SDL_Renderer *r, Uint8 *a, Uint8 *b, Uint8 *c, Uint8 *d) {
    *a = r->color[0]; *b = r->color[1]; *c = r->color[2]; *d = r->color[3]; return 0;
}
int SDL_RenderSetViewport(SDL_Renderer *r, const SDL_Rect *rect) {
    int w, h;
    output_size(r, &w, &h);
    Area all = {0, 0, w, h};
    r->now.viewport = rect ? in_pixels(rect, r->now.sx, r->now.sy) : all;
    return 0;
}
void SDL_RenderGetViewport(SDL_Renderer *r, SDL_Rect *rect) { *rect = in_units(r->now.viewport, r->now.sx, r->now.sy); }
int SDL_RenderSetClipRect(SDL_Renderer *r, const SDL_Rect *rect) {
    Area none = {0, 0, 0, 0};
    r->now.clipping = rect ? SDL_TRUE : SDL_FALSE;
    r->now.clip = rect ? in_pixels(rect, r->now.sx, r->now.sy) : none;
    return 0;
}
void SDL_RenderGetClipRect(SDL_Renderer *r, SDL_Rect *rect) { *rect = in_units(r->now.clip, r->now.sx, r->now.sy); }
SDL_bool SDL_RenderIsClipEnabled(SDL_Renderer *r) { return r->now.clipping; }
int SDL_RenderSetScale(SDL_Renderer *r, float x, float y) { r->now.sx = x; r->now.sy = y; return 0; }
void SDL_RenderGetScale(SDL_Renderer *r, float *x, float *y) { *x = r->now.sx; *y = r->now.sy; }
static void letterbox(SDL_Renderer *r) {
    int w, h, lw = r->now.lw, lh = r->now.lh;
    output_size(r, &w, &h);
    float want = (float)lw / lh, real = (float)w / h, scale;
    SDL_Rect view = {0, 0, w, h};
    if (want - real < 0.0001 && real - want < 0.0001) {
        scale = (float)w / lw;
    } else if (want > real) {
        scale = (float)w / lw;
        view.h = (int)(lh * scale);
        view.y = (h - view.h) / 2;
    } else {
        scale = (float)h / lh;
        view.w = (int)(lw * scale);
        view.x = (w - view.w) / 2;
    }
    Area area = {view.x, view.y, view.w, view.h};
    r->now.viewport = area;
    r->now.sx = r->now.sy = scale;
}
int SDL_RenderSetLogicalSize(SDL_Renderer *r, int w, int h) {
    if (!w || !h) {
        r->now.lw = r->now.lh = 0;
        SDL_RenderSetViewport(r, NULL);
        SDL_RenderSetScale(r, 1, 1);
        return 0;
    }
    r->now.lw = w; r->now.lh = h;
    letterbox(r);
    return 0;
}
void SDL_RenderGetLogicalSize(SDL_Renderer *r, int *w, int *h) { *w = r->now.lw; *h = r->now.lh; }

static void resize(SDL_Window *w, int x, int y) {
    if (w->w == x && w->h == y) return;
    w->w = x; w->h = y;
    if (renderer.window != w) return;
    SDL_Texture *saved = renderer.target;
    SDL_SetRenderTarget(&renderer, NULL);
    if (renderer.now.lw) letterbox(&renderer);
    else SDL_RenderSetViewport(&renderer, NULL);
    SDL_SetRenderTarget(&renderer, saved);
}
void SDL_SetWindowSize(SDL_Window *w, int x, int y) { resize(w, x, y); }
int SDL_SetWindowFullscreen(SDL_Window *w, Uint32 flags) { if (flags) resize(w, 960, 544); return 0; }

static int mouse_x, mouse_y, queued;
static SDL_Event queue;
Uint32 SDL_GetMouseState(int *x, int *y) { if (x) *x = mouse_x; if (y) *y = mouse_y; return 1; }

/* A finger on the screen, as SDL's Vita driver and SDL itself report it: a finger event as a fraction of the
 * screen, and a mouse event placed as if the window covered the screen. Watchers then see both. */
static SDL_Event finger, pointer;
static void touch(int screen_x, int screen_y) {
    float x = screen_x / 960.0f, y = screen_y / 544.0f;
    int wx = (int)(x * window.w), wy = (int)(y * window.h);
    mouse_x = wx = wx < 0 ? 0 : wx >= window.w ? window.w - 1 : wx;
    mouse_y = wy = wy < 0 ? 0 : wy >= window.h ? window.h - 1 : wy;
    memset(&finger, 0, sizeof finger);
    finger.tfinger.type = SDL_FINGERDOWN; finger.tfinger.touchId = 1; finger.tfinger.x = x; finger.tfinger.y = y;
    memset(&pointer, 0, sizeof pointer);
    pointer.motion.type = SDL_MOUSEMOTION; pointer.motion.x = wx; pointer.motion.y = wy;
    dispatch(&finger);
    dispatch(&pointer);
}
static int near(float a, float b) { return a - b < 0.002f && b - a < 0.002f; }
int SDL_PollEvent(SDL_Event *e) { if (!queued) return 0; if (e) { *e = queue; queued = 0; } return 1; }
int SDL_WaitEvent(SDL_Event *e) { return SDL_PollEvent(e); }
int SDL_WaitEventTimeout(SDL_Event *e, int t) { (void)t; return SDL_PollEvent(e); }
static int pumps;
void SDL_PumpEvents(void) { pumps++; }
int SDL_NumJoysticks(void) { return 1; }
SDL_Joystick *SDL_JoystickOpen(int i) { (void)i; return (SDL_Joystick *)&window; }
SDL_GameController *SDL_GameControllerOpen(int i) { (void)i; return (SDL_GameController *)&window; }
SDL_bool SDL_IsGameController(int i) { (void)i; return SDL_TRUE; }
SDL_Scancode SDL_GetScancodeFromName(const char *name) {
    static const struct { const char *name; int code; } keys[] = {
        {"Up", 82}, {"Down", 81}, {"Left", 80}, {"Right", 79}, {"Space", 44}, {"Escape", 41}, {"Return", 40},
        {"Left Ctrl", 224}, {"Left Alt", 226}, {"Left Shift", 225}, {"Tab", 43}, {"P", 19}};
    for (size_t i = 0; i < sizeof keys / sizeof *keys; i++)
        if (!strcasecmp(keys[i].name, name)) return keys[i].code;
    return 0;
}
static Uint32 ticks;
Uint32 SDL_GetTicks(void) { return ticks; }
void SDL_Delay(Uint32 ms) { ticks += ms; }
static char logged[4096];
void vfd_log(const char *format, ...) {
    va_list args; va_start(args, format);
    size_t used = strlen(logged);
    vsnprintf(logged + used, sizeof logged - used, format, args);
    used = strlen(logged);
    snprintf(logged + used, sizeof logged - used, "\n");
    va_end(args);
}

/* SDL's own function for reporting a key, which the added code calls. */
static char keys_sent[512];
int SDL_SendKeyboardKey(Uint8 state, SDL_Scancode code) {
    size_t used = strlen(keys_sent);
    snprintf(keys_sent + used, sizeof keys_sent - used, "%c%d ", state ? '+' : '-', code);
    return 1;
}

/* Its functions for a mouse. The mouse is kept as SDL keeps it, and watchers see the event. */
static char mouse_sent[512];
static SDL_Event motion;
static int cursor = SDL_ENABLE;
int SDL_SendMouseMotion(SDL_Window *w, Uint32 mouse, int relative, int x, int y) {
    CHECK(w == &window && mouse == 0 && !relative && x >= 0 && y >= 0 && x < w->w && y < w->h);
    if (x == mouse_x && y == mouse_y) return 0;
    memset(&motion, 0, sizeof motion);
    motion.motion.type = SDL_MOUSEMOTION; motion.motion.x = mouse_x = x; motion.motion.y = mouse_y = y;
    dispatch(&motion);
    return 1;
}
int SDL_SendMouseButton(SDL_Window *w, Uint32 mouse, Uint8 state, Uint8 button) {
    size_t used = strlen(mouse_sent);
    CHECK(w == &window && mouse == 0);
    snprintf(mouse_sent + used, sizeof mouse_sent - used, "%c%d ", state ? '+' : '-', button);
    return 1;
}
int SDL_SendMouseWheel(SDL_Window *w, Uint32 mouse, float x, float y, SDL_MouseWheelDirection direction) {
    size_t used = strlen(mouse_sent);
    CHECK(w == &window && mouse == 0 && x == 0 && direction == SDL_MOUSEWHEEL_NORMAL);
    snprintf(mouse_sent + used, sizeof mouse_sent - used, "wheel%+d ", (int)y);
    return 1;
}
int SDL_ShowCursor(int toggle) { int was = cursor; if (toggle >= 0) cursor = toggle; return was; }
SDL_Cursor *SDL_CreateCursor(const Uint8 *data, const Uint8 *mask, int w, int h, int x, int y) {
    static char cursors[8];
    static int count;
    (void)data; (void)mask; (void)w; (void)h; (void)x; (void)y;
    return (SDL_Cursor *)&cursors[count++];
}
void SDL_SetCursor(SDL_Cursor *c) { (void)c; }
SDL_Window *SDL_GetKeyboardFocus(void) { return &window; }
static int touch_clicks;
SDL_bool SDL_SetHintWithPriority(const char *name, const char *value, SDL_HintPriority priority) {
    CHECK(!strcmp(name, SDL_HINT_VITA_TOUCH_MOUSE_DEVICE) && !strcmp(value, "0") && priority == SDL_HINT_DEFAULT);
    touch_clicks = 1;
    return SDL_TRUE;
}

static unsigned int buttons;
static int stick_x = 128, stick_y = 128, right_x = 128, right_y = 128;
int sceCtrlSetSamplingMode(int mode) { (void)mode; return 0; }
int sceCtrlPeekBufferPositive(int port, SceCtrlData *data, int count) {
    (void)port; (void)count;
    memset(data, 0, sizeof *data);
    data->buttons = buttons; data->lx = stick_x; data->ly = stick_y;
    data->rx = right_x; data->ry = right_y;
    return 1;
}

/* ------------------------------------------------ scenarios */
static SDL_Renderer *start(int w, int h) {
    window.w = w; window.h = h;
    return vfd_CreateRenderer(&window, -1, 0);
}
static int near_to(int v, int low, int high) { return v >= low - 1 && v <= high + 1; }
static int mouse(int *x, int *y) { vfd_GetMouseState(x, y); return *x; }
static int is_rect(SDL_Rect r, int x, int y, int w, int h) {
    if (r.x == x && r.y == y && r.w == w && r.h == h) return 1;
    printf("rect {%d, %d, %d, %d}\n", r.x, r.y, r.w, r.h);
    return 0;
}
static const char *clicked(void) {
    static char copied[512];
    mouse_sent[0] = 0;
    vfd_PumpEvents();
    strcpy(copied, mouse_sent);
    return copied;
}
static void hold(int ms) { for (; ms > 0; ms -= 20) { ticks += 20; vfd_PumpEvents(); } }
static const char *sent(void) {
    static char copied[512];
    keys_sent[0] = 0;
    vfd_PumpEvents();
    strcpy(copied, keys_sent);
    return copied;
}

int main(int argc, char **argv) {
    const char *scenario = argc > 1 ? argv[1] : "";

    if (!strcmp(scenario, "fit")) {
        SDL_Renderer *r = start(640, 400);
        CHECK(r->target && r->target->w == 640 && r->target->h == 400);  /* the game draws off screen */
        CHECK(vfd_GetRenderTarget(r) == NULL);                           /* and sees an ordinary window */
        SDL_Texture *screen = r->target;
        SDL_SetRenderDrawColor(r, 9, 8, 7, 6);
        vfd_RenderPresent(r);
        CHECK(presented == 1 && copy.texture == screen && copy.target == NULL);
        CHECK(is_rect(copy.to, 45, 0, 870, 544));                        /* 16:10 kept */
        CHECK(is_rect(copy.viewport, 0, 0, 960, 544));
        CHECK(cleared == 1 && clear_color[0] == 0 && clear_color[1] == 0 && clear_color[2] == 0);
        CHECK(r->color[0] == 9 && r->color[3] == 6 && r->target == screen);
    } else if (!strcmp(scenario, "shapes")) {
        SDL_Renderer *r = start(640, 480);
        vfd_RenderPresent(r);
        CHECK(is_rect(copy.to, 117, 0, 725, 544));
        r = start(1280, 480);                                            /* wider than the Vita */
        vfd_RenderPresent(r);
        CHECK(is_rect(copy.to, 0, 92, 960, 360));
        r = start(1920, 1088);
        vfd_RenderPresent(r);
        CHECK(is_rect(copy.to, 0, 0, 960, 544));
    } else if (!strcmp(scenario, "own-scaling")) {
        SDL_Renderer *r = start(960, 544);                               /* already fills the screen */
        CHECK(r->target == NULL && made == 0);
        vfd_RenderPresent(r);
        CHECK(presented == 1 && cleared == 0 && copy.texture == NULL);
    } else if (!strcmp(scenario, "off")) {
        SDL_Renderer *r = start(640, 400);
        CHECK(r->target == NULL && made == 0);
    } else if (!strcmp(scenario, "resize")) {
        SDL_Renderer *r = start(320, 200);
        SDL_Texture *first = r->target;
        vfd_SetWindowSize(&window, 640, 480);
        CHECK(!first->live && r->target && r->target->w == 640 && r->target->h == 480);
        vfd_SetWindowFullscreen(&window, SDL_WINDOW_FULLSCREEN_DESKTOP); /* the game takes over */
        CHECK(r->target == NULL);
        vfd_SetWindowFullscreen(&window, 0);
        vfd_SetWindowSize(&window, 640, 400);
        CHECK(r->target && r->target->h == 400);
        vfd_DestroyRenderer(r);
        r = start(640, 400);
        CHECK(r->target && r->target->live);
        /* The game's own logical size stays when it goes fullscreen. */
        vfd_RenderSetLogicalSize(r, 320, 200);
        vfd_SetWindowFullscreen(&window, SDL_WINDOW_FULLSCREEN_DESKTOP);
        CHECK(r->target == NULL && r->now.lw == 320 && r->now.lh == 200);
    } else if (!strcmp(scenario, "software")) {
        window.w = 640; window.h = 400;                                  /* SDL can only draw inside the window */
        SDL_Renderer *r = vfd_CreateRenderer(&window, -1, SDL_RENDERER_SOFTWARE);
        CHECK(r->target == NULL && made == 0);
    } else if (!strcmp(scenario, "state")) {
        SDL_Renderer *r = start(640, 400);
        SDL_Rect view = {10, 20, 300, 200}, clip = {1, 2, 3, 4}, now;
        int w, h;
        float sx, sy;
        vfd_RenderGetLogicalSize(r, &w, &h);
        CHECK(w == 0 && h == 0);                                         /* as on a window */
        vfd_RenderSetLogicalSize(r, 320, 200);
        SDL_RenderSetScale(r, 2, 3);
        SDL_RenderSetViewport(r, &view);
        SDL_RenderSetClipRect(r, &clip);
        vfd_RenderPresent(r);
        SDL_RenderGetViewport(r, &now);
        CHECK(is_rect(now, 10, 20, 300, 200));
        SDL_RenderGetScale(r, &sx, &sy);
        CHECK(sx == 2 && sy == 3);
        SDL_RenderGetClipRect(r, &now);
        CHECK(SDL_RenderIsClipEnabled(r) && is_rect(now, 1, 2, 3, 4));
        vfd_RenderGetLogicalSize(r, &w, &h);
        CHECK(w == 320 && h == 200);
        /* The game's own render target, and back again. */
        SDL_Texture *mine = SDL_CreateTexture(r, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_TARGET, 64, 64);
        SDL_Texture *screen = r->target;
        CHECK(vfd_SetRenderTarget(r, mine) == 0 && vfd_GetRenderTarget(r) == mine);
        vfd_RenderSetLogicalSize(r, 32, 32);                             /* belongs to the texture */
        CHECK(vfd_SetRenderTarget(r, NULL) == 0 && vfd_GetRenderTarget(r) == NULL && r->target == screen);
        SDL_RenderGetViewport(r, &now);
        CHECK(is_rect(now, 10, 20, 300, 200));
        vfd_RenderGetLogicalSize(r, &w, &h);
        CHECK(w == 320 && h == 200);
    } else if (!strcmp(scenario, "pointer")) {
        SDL_Renderer *r = start(640, 400);
        (void)r;
        SDL_Event e;
        /* SDL reports a touch at the picture's top left corner (screen 45, 0) as window 30, 0. */
        e.motion.type = SDL_MOUSEMOTION; e.motion.x = 30; e.motion.y = 0; e.motion.xrel = 87; e.motion.yrel = 0;
        dispatch(&e);
        CHECK(e.motion.x == 0 && e.motion.y == 0 && e.motion.xrel == 96);
        e.button.type = SDL_MOUSEBUTTONDOWN; e.button.x = 320; e.button.y = 200;
        dispatch(&e);
        CHECK(e.button.x == 320 && e.button.y == 200);                   /* the centre stays the centre */
        e.tfinger.type = SDL_FINGERDOWN; e.tfinger.x = 915.0f / 960; e.tfinger.y = 1; e.tfinger.dx = e.tfinger.dy = 0;
        dispatch(&e);
        CHECK(e.tfinger.x > 0.999f && e.tfinger.x < 1.001f && e.tfinger.y == 1);
        e.tfinger.x = 0;                                                 /* on the black bar */
        dispatch(&e);
        CHECK(e.tfinger.x == 0);
        mouse_x = 30; mouse_y = 200;
        int x, y;
        CHECK(vfd_GetMouseState(&x, &y) == 1 && x == 0 && y == 200);
    } else if (!strcmp(scenario, "finger")) {                           /* finding 1 */
        SDL_Renderer *r = start(640, 400);
        for (int frame = 0; frame < 3; frame++) {
            touch(480, 272);
            CHECK(near(finger.tfinger.x, 0.5f) && near(finger.tfinger.y, 0.5f));
            CHECK(pointer.motion.x == 320 && pointer.motion.y == 200);
            vfd_RenderPresent(r);
        }
    } else if (!strcmp(scenario, "logical-tap")) {                      /* finding 2 */
        SDL_Renderer *r = start(640, 400);
        vfd_RenderSetLogicalSize(r, 320, 200);
        for (int frame = 0; frame < 3; frame++) {
            touch(480, 272);
            CHECK(pointer.motion.x == 160 && pointer.motion.y == 100);
            CHECK(near(finger.tfinger.x, 0.5f) && near(finger.tfinger.y, 0.5f));
            int x, y;
            vfd_GetMouseState(&x, &y);                                   /* window positions, as plain SDL gives */
            CHECK(x == 320 && y == 200);
            vfd_RenderPresent(r);
            CHECK(is_rect(copy.to, 45, 0, 870, 544));
        }
        vfd_RenderSetLogicalSize(r, 0, 0);
        touch(480, 272);
        CHECK(pointer.motion.x == 320 && pointer.motion.y == 200);
    } else if (!strcmp(scenario, "fullscreen-logical")) {               /* finding 3 */
        SDL_Renderer *r = start(960, 544);
        vfd_RenderSetLogicalSize(r, 320, 200);
        vfd_SetWindowSize(&window, 640, 400);
        vfd_RenderPresent(r);
        CHECK(is_rect(copy.to, 45, 0, 870, 544));
        vfd_RenderPresent(r);
        CHECK(is_rect(copy.to, 45, 0, 870, 544));
        int w, h;
        vfd_RenderGetLogicalSize(r, &w, &h);
        CHECK(w == 320 && h == 200);
    } else if (!strcmp(scenario, "destroy-target")) {                   /* finding 4 */
        SDL_Renderer *r = start(640, 400);
        SDL_Texture *screen = r->target;
        SDL_Texture *mine = SDL_CreateTexture(r, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_TARGET, 64, 64);
        vfd_SetRenderTarget(r, mine);
        vfd_DestroyTexture(mine);
        CHECK(!mine->live && r->target == screen && vfd_GetRenderTarget(r) == NULL);
        vfd_RenderPresent(r);
        CHECK(cleared == 1 && is_rect(copy.to, 45, 0, 870, 544));
        SDL_Texture *other = SDL_CreateTexture(r, SDL_PIXELFORMAT_ABGR8888, SDL_TEXTUREACCESS_TARGET, 8, 8);
        vfd_DestroyTexture(other);                                       /* not the target: nothing moves */
        CHECK(!other->live && r->target == screen);
    } else if (!strcmp(scenario, "bars")) {                             /* finding 5 */
        SDL_Renderer *r = start(640, 400);
        int x, y;
        vfd_RenderPresent(r);
        touch(5, 272);
        vfd_GetMouseState(&x, &y);
        CHECK(pointer.motion.x == 0 && x == 0 && finger.tfinger.x == 0);
        touch(955, 272);
        vfd_GetMouseState(&x, &y);
        CHECK(pointer.motion.x == 639 && x == 639 && finger.tfinger.x == 1);
        r = start(1280, 480);                                            /* bars above and below */
        touch(480, 5);
        CHECK(pointer.motion.y == 0);
        touch(480, 540);
        CHECK(pointer.motion.y == 479);
    } else if (!strcmp(scenario, "keys")) {
        CHECK(!strcmp(sent(), ""));
        buttons = SCE_CTRL_CROSS;
        CHECK(!strcmp(sent(), "+44 "));                                  /* Space */
        CHECK(!strcmp(sent(), ""));                                      /* held, not repeated */
        buttons = 0;
        CHECK(!strcmp(sent(), "-44 "));
        buttons = SCE_CTRL_CIRCLE;
        CHECK(!strcmp(sent(), "+41 "));
        buttons = SCE_CTRL_START | SCE_CTRL_CIRCLE;
        CHECK(!strcmp(sent(), "+40 "));
        buttons = SCE_CTRL_UP;
        CHECK(!strcmp(sent(), "+82 -41 -40 "));
        buttons = 0; stick_y = 10;                                       /* stick up: the same key as the D-pad */
        CHECK(!strcmp(sent(), ""));
        stick_y = 128; stick_x = 250;
        CHECK(!strcmp(sent(), "-82 +79 "));
        stick_x = 150;                                                   /* inside the dead zone */
        CHECK(!strcmp(sent(), "-79 "));
        SDL_Event e;
        buttons = SCE_CTRL_SQUARE;
        keys_sent[0] = 0;
        vfd_PollEvent(&e);
        CHECK(!strcmp(keys_sent, "+224 "));
        buttons = 0;
        keys_sent[0] = 0;
        CHECK(vfd_WaitEventTimeout(&e, 20) == 0 && ticks >= 20);
        CHECK(!strcmp(keys_sent, "-224 "));
        CHECK(vfd_NumJoysticks() == 0 && vfd_JoystickOpen(0) == NULL);   /* one source of input, not two */
        CHECK(vfd_GameControllerOpen(0) == NULL && !vfd_IsGameController(0));
    } else if (!strcmp(scenario, "custom-keys")) {
        buttons = SCE_CTRL_CROSS;
        CHECK(!strcmp(sent(), "+40 "));                                  /* changed to Return */
        buttons = SCE_CTRL_CIRCLE;
        CHECK(!strcmp(sent(), "-40 "));                                  /* circle = none */
        buttons = SCE_CTRL_SQUARE;
        CHECK(!strcmp(sent(), "+224 "));                                 /* an unknown key keeps the default */
        CHECK(strstr(logged, "Banana") && strstr(logged, "wibble") && strstr(logged, "yes please"));
    } else if (!strcmp(scenario, "no-controls")) {
        buttons = SCE_CTRL_CROSS;
        CHECK(!strcmp(sent(), "") && pumps == 1);
        CHECK(touch_clicks);                                             /* touch is a setting of its own */
        CHECK(vfd_NumJoysticks() == 1 && vfd_JoystickOpen(0) != NULL);
        CHECK(vfd_GameControllerOpen(0) != NULL && vfd_IsGameController(0));
    } else if (!strcmp(scenario, "pointer-moves")) {
        SDL_Renderer *r = start(480, 640);                               /* shown at 408x544, from 276 */
        int x, y;
        vfd_PumpEvents();
        CHECK(near_to(mouse(&x, &y), 240, 240) && near_to(y, 320, 320));                         /* starts in the middle, and shows */
        vfd_RenderPresent(r);
        CHECK(arrows == 1 && arrow.x == 480 && arrow.y == 272);
        stick_x = 255;
        hold(100);
        CHECK(motion.motion.x > 250 && motion.motion.x < 270);           /* starts slowly */
        hold(200);
        CHECK(motion.motion.x > 300 && motion.motion.x < 400 && near_to(motion.motion.y, 320, 320));
        hold(2000);
        CHECK(motion.motion.x >= 477 && motion.motion.x <= 479);         /* stops at the picture's edge */
        vfd_RenderPresent(r);
        CHECK(arrow.x == 683);
        stick_x = 140;                                                   /* a stick that rests off centre */
        x = mouse_x;
        hold(1000);
        CHECK(mouse_x == x);
        stick_x = 128; stick_y = 60;                                     /* a light push is slower */
        hold(100);
        CHECK(motion.motion.y < 320 && motion.motion.y > 310);
        stick_y = 128;
        CHECK(!strcmp(sent(), ""));                                      /* and none of it types keys */
        buttons = SCE_CTRL_CROSS;
        CHECK(!strcmp(clicked(), "+1 "));
        CHECK(!strcmp(clicked(), ""));
        buttons = SCE_CTRL_CIRCLE;
        CHECK(!strcmp(clicked(), "-1 +3 ") );
        buttons = SCE_CTRL_SQUARE;
        CHECK(!strcmp(clicked(), "-3 +2 "));
        buttons = SCE_CTRL_LTRIGGER;
        CHECK(!strcmp(clicked(), "-2 wheel-1 "));
        CHECK(!strcmp(clicked(), ""));
        buttons = 0;
        CHECK(!strcmp(clicked(), ""));                                   /* letting go of the wheel is nothing */
        CHECK(!strcmp(sent(), ""));
        cursor = 0;                                                      /* the game draws its own */
        arrows = 0;
        vfd_RenderPresent(r);
        CHECK(arrows == 0);
        cursor = 1;                                                      /* or hides it with a blank cursor */
        const Uint8 nothing[2] = {0, 0}, dot[2] = {1, 1};
        SDL_Cursor *blank = vfd_CreateCursor(nothing, nothing, 8, 2, 0, 0), *cross = vfd_CreateCursor(dot, dot, 8, 2, 0, 0);
        vfd_SetCursor(blank);
        vfd_RenderPresent(r);
        CHECK(arrows == 0);
        vfd_SetCursor(cross);
        vfd_RenderPresent(r);
        CHECK(arrows == 1);
    } else if (!strcmp(scenario, "pointer-touch")) {
        SDL_Renderer *r = start(960, 544);
        CHECK(touch_clicks && r->target);                                /* a stand-in, to draw the pointer over */
        hold(20);
        vfd_RenderPresent(r);
        CHECK(arrows == 1 && is_rect(copy.to, 0, 0, 960, 544));
        touch(100, 50);
        hold(100);                                                       /* a waiting game: shown again without it */
        CHECK(arrows == 1 && presented == 2 && mouse_x == 100 && mouse_y == 50);
        buttons = SCE_CTRL_CROSS;                                        /* clicks where the finger was, and shows */
        CHECK(!strcmp(clicked(), "+1 ") && mouse_x == 100);
        hold(100);
        CHECK(arrows == 2 && presented == 3 && arrow.x == 100 && arrow.y == 50);
        hold(500);
        CHECK(presented == 3);                                           /* nothing moved, nothing shown */
        stick_y = 255;
        hold(200);
        CHECK(presented > 3 && arrow.x == 100 && arrow.y > 60);
        vfd_DestroyRenderer(r);
        r = start(960, 544);
        int before = presented;
        hold(200);
        CHECK(presented == before);                                      /* the new picture is not drawn yet */
        vfd_RenderPresent(r);
        hold(200);
        CHECK(presented > before + 1);
    } else if (!strcmp(scenario, "touch-off")) {
        start(640, 400);
        CHECK(!touch_clicks);
    } else {
        printf("unknown scenario\n");
        return 2;
    }
    return 0;
}
