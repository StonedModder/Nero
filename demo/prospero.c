/* Nero's SDL2 frontend. It accepts events only from its own active gamepad.
 * Build with the PS5 SDL2 development package, not the desktop compiler. */
#define SDL_MAIN_HANDLED 1
#include <SDL.h>
#include <stdint.h>
#include <sys/time.h>
#include <string.h>
#include <stdio.h>
#include "../native/nero.h"

#ifndef NERO_BUILD
#error Supply a hexadecimal NERO_BUILD string for evidence correlation
#endif

static uint8_t pixels[NERO_BYTES];
static Nero app;
static Uint32 start;

typedef struct {
    SDL_GameController *pad;
    SDL_JoystickID id;
    int focused, running;
} Session;

static void event_log(const char *event)
{
    fprintf(stderr, "{\"build\":\"%s\",\"ms\":%u,\"event\":\"%s\",\"scene\":\"%s\","
            "\"frame\":%u,\"beat\":%u,\"fps\":%u,\"background\":%u,\"counter\":%u,\"stars\":%u}\n",
            NERO_BUILD, (unsigned)(SDL_GetTicks()-start), event, nero_scene(&app),
            (unsigned)app.frame_id, (unsigned)app.heartbeat, (unsigned)app.fps,
            app.background, (unsigned)app.counter, app.stars);
}

#ifndef NERO_FRAME_SOURCE
#define NERO_FRAME_SOURCE "app"
#endif

/* Only the current app's logical RGB surface, never the system display.
 * Publish one complete sample after the first present or an input edge.
 * No continuous recording, background writes or arbitrary output paths. */
static char destination[1024], temporary[1024];
static int snapshot_due, snapshot_enabled;
static unsigned long long capture_session;

static int snapshot_open(const char *prefs)
{
    snapshot_due = snapshot_enabled = 0;
    if (!prefs || !*prefs) return 0;
    size_t n = strlen(prefs);
    if (n > sizeof temporary - sizeof "Nero.frame.tmp" ||
        (prefs[n-1] != '/' && prefs[n-1] != '\\')) return 0;
    memcpy(destination, prefs, n);
    memcpy(temporary, prefs, n);
    memcpy(destination+n, "Nero.frame", sizeof "Nero.frame");
    memcpy(temporary+n, "Nero.frame.tmp", sizeof "Nero.frame.tmp");
    capture_session = (unsigned long long)SDL_GetPerformanceCounter();
    snapshot_due = snapshot_enabled = 1;
    return 1;
}

static void snapshot_write(void)
{
    struct timeval tv;
    snapshot_due = 0;
    if (!snapshot_enabled) return;
    if (gettimeofday(&tv, NULL) || tv.tv_sec <= 0) {
        event_log("capture_clock_error");
        return;
    }
    const unsigned long long ms = (unsigned long long)tv.tv_sec*1000u + tv.tv_usec/1000u;
    FILE *out = fopen(temporary, "wb");
    if (!out) { event_log("capture_open_error"); return; }
    int ok = fprintf(out,
        "{\"version\":1,\"source\":\"%s\",\"build\":\"%s\",\"session\":\"%016llx\","
        "\"captured_ms\":%llu,\"frame_id\":%u,\"width\":%d,\"height\":%d,\"format\":\"RGB24\","
        "\"beat\":%u,\"scene\":\"%s\",\"background\":%u,\"counter\":%u,\"stars\":%u,\"fps\":%u}\n",
        NERO_FRAME_SOURCE, NERO_BUILD, capture_session, ms, (unsigned)app.frame_id,
        NERO_WIDTH, NERO_HEIGHT, (unsigned)app.heartbeat, nero_scene(&app),
        app.background, (unsigned)app.counter, app.stars, (unsigned)app.fps) > 0 &&
        fwrite(pixels, 1, sizeof pixels, out) == sizeof pixels;
    if (fclose(out) != 0 || !ok || rename(temporary, destination) != 0) {
        remove(temporary);
        event_log("capture_write_error");
    } else event_log("frame_saved");
}

static void suspend_input(void)
{
    snapshot_due = 0;
    if (app.scene == NERO_PLAY) nero_action(&app, "circle");
    nero_release_all(&app);
}

static void detach(Session *s)
{
    suspend_input();
    snapshot_due = s->focused && s->running && snapshot_enabled;
    if (s->pad) SDL_GameControllerClose(s->pad);
    s->id = -1;
    s->pad = NULL;
}

static void attach(Session *s, int index)
{
    if (s->pad || index < 0 || !SDL_IsGameController(index)) return;
    s->pad = SDL_GameControllerOpen(index);
    if (!s->pad) return;
    s->id = SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(s->pad));
    if (s->id < 0) detach(s);
    else event_log("controller_ready");
}

static void route(Session *s, const SDL_Event *e)
{
    static const char *const keys[SDL_CONTROLLER_BUTTON_MAX] = {
        [SDL_CONTROLLER_BUTTON_A] = "cross", [SDL_CONTROLLER_BUTTON_B] = "circle",
        [SDL_CONTROLLER_BUTTON_Y] = "triangle", [SDL_CONTROLLER_BUTTON_DPAD_UP] = "up",
        [SDL_CONTROLLER_BUTTON_DPAD_DOWN] = "down", [SDL_CONTROLLER_BUTTON_DPAD_LEFT] = "left",
        [SDL_CONTROLLER_BUTTON_DPAD_RIGHT] = "right"
    };
    if (!s->running) return;
    switch (e->type) {
    case SDL_QUIT: case SDL_APP_TERMINATING:
        s->running = 0;
        nero_release_all(&app);
        break;
    case SDL_APP_WILLENTERBACKGROUND:
        s->focused = 0; suspend_input(); break;
    case SDL_APP_DIDENTERFOREGROUND:
        s->focused = 1; snapshot_due = snapshot_enabled; break;
    case SDL_WINDOWEVENT:
        if (e->window.event == SDL_WINDOWEVENT_FOCUS_LOST) {
            s->focused = 0; suspend_input();
        } else if (e->window.event == SDL_WINDOWEVENT_FOCUS_GAINED) {
            s->focused = 1; snapshot_due = snapshot_enabled;
        }
        break;
    case SDL_CONTROLLERDEVICEADDED: attach(s, e->cdevice.which); break;
    case SDL_CONTROLLERDEVICEREMOVED:
        if (s->id == e->cdevice.which) { detach(s); event_log("controller_lost"); }
        break;
    case SDL_CONTROLLERBUTTONUP: case SDL_CONTROLLERBUTTONDOWN: {
        const unsigned button = e->cbutton.button;
        if (!s->focused || s->id < 0 || s->id != e->cbutton.which) break;
        if (e->type == SDL_CONTROLLERBUTTONUP) { nero_release_all(&app); break; }
        if (button == SDL_CONTROLLER_BUTTON_START && app.scene == NERO_PAUSE) {
            s->running = 0; nero_release_all(&app); break;
        }
        if (button == SDL_CONTROLLER_BUTTON_X) snapshot_due = snapshot_enabled;
        else if (button < SDL_CONTROLLER_BUTTON_MAX && keys[button]) {
            nero_action(&app, keys[button]);
            snapshot_due = snapshot_enabled;
        }
        break;
    }
    default: break;
    }
}

static int present(SDL_Renderer *renderer, SDL_Texture *frame)
{
    nero_render(&app, pixels);
    if (SDL_UpdateTexture(frame, NULL, pixels, NERO_WIDTH*3) != 0 ||
        SDL_RenderClear(renderer) != 0 || SDL_RenderCopy(renderer, frame, NULL, NULL) != 0) return 0;
    SDL_RenderPresent(renderer);
    if (snapshot_due) snapshot_write();
    return 1;
}

int main(void)
{
    Session s = {NULL, -1, 1, 1};
    SDL_Window *window = NULL;
    SDL_Renderer *renderer = NULL;
    SDL_Texture *frame = NULL;
    char *prefs = NULL;
    Uint32 prev, last_log, last_scan;
    int result = 1;
    SDL_SetMainReady();
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER | SDL_INIT_TIMER) != 0) goto end;
    start = SDL_GetTicks();
    prefs = SDL_GetPrefPath("Nero", "StarTrail");
    nero_init_at(&app, event_log, prefs);
    if (!snapshot_open(prefs)) event_log("capture_unavailable");
    window = SDL_CreateWindow("Nero", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                              1920, 1080, SDL_WINDOW_SHOWN | SDL_WINDOW_FULLSCREEN_DESKTOP);
    if (!window) goto end;
    renderer = SDL_CreateRenderer(window, -1, SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    if (!renderer) renderer = SDL_CreateRenderer(window, -1, 0);
    if (!renderer || SDL_RenderSetLogicalSize(renderer, NERO_WIDTH, NERO_HEIGHT) != 0) goto end;
    frame = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB24, SDL_TEXTUREACCESS_STREAMING,
                              NERO_WIDTH, NERO_HEIGHT);
    if (!frame) goto end;
    prev = last_log = SDL_GetTicks(); last_scan = prev - 1000u;
    while (s.running) {
        SDL_Event e;
        Uint32 now = SDL_GetTicks();
        for (int n=0; n<128 && s.running && SDL_PollEvent(&e); ++n) route(&s, &e);
        if (!s.running) break;
        if (s.pad && !SDL_GameControllerGetAttached(s.pad)) detach(&s);
        if (!s.pad && now-last_scan >= 1000u) {
            int count = SDL_NumJoysticks();
            for (int i=0; !s.pad && i<count; ++i) attach(&s, i);
            last_scan = now;
        }
        if (!s.focused) { prev = now; SDL_Delay(40); continue; }
        nero_tick(&app, now-prev); prev = now;
        if (!present(renderer, frame)) goto end;
        if (app.frame_id == 1) event_log("first_present");
        if (now-last_log >= 1000u) { event_log("heartbeat"); last_log = now; }
        Uint32 used = SDL_GetTicks()-now;
        if (used < 16u) SDL_Delay(16u-used);
    }
    result = 0;
end:
    event_log(result ? "display_error" : "stopped");
    detach(&s);
    if (frame) SDL_DestroyTexture(frame);
    if (renderer) SDL_DestroyRenderer(renderer);
    if (window) SDL_DestroyWindow(window);
    SDL_free(prefs);
    SDL_Quit();
    return result;
}
