/* Host-side event seam for the production SDL view; never opens a real pad. */
#define NERO_FRAME_SOURCE "host"
#define main nero_sdl_entry
#define NERO_BUILD "frontend-test"
#include "../../demo/prospero.c"
#undef main
#include <assert.h>
#include <string.h>

static void button(Session *s, int pad, Uint8 b, Uint32 type)
{
    SDL_Event e = {0};
    e.type = type;
    e.cbutton.which = pad;
    e.cbutton.button = b;
    route(s, &e);
}

static void tap(Session *s, Uint8 b)
{
    button(s, s->id, b, SDL_CONTROLLERBUTTONDOWN);
    button(s, s->id, b, SDL_CONTROLLERBUTTONUP);
    assert(!app.input_active);
}

static void picture(SDL_Renderer *r, SDL_Texture *t, int expected)
{
    static Uint8 visible[NERO_BYTES];
    nero_tick(&app, 17);
    assert(present(r, t));
    assert(SDL_RenderReadPixels(r, NULL, SDL_PIXELFORMAT_RGB24, visible, NERO_WIDTH*3) == 0);
    assert(memcmp(visible, pixels, NERO_BYTES) == 0);
    assert(visible[0] == expected && visible[1] != 0 && visible[2] != 0);
    FILE *f = fopen("Nero.frame", "rb");
    assert(f);
    char metadata[512];
    assert(fgets(metadata, sizeof metadata, f));
    assert(strstr(metadata, "\"source\":\"host\""));
    assert(strstr(metadata, "\"build\":\"frontend-test\""));
    static uint8_t saved[NERO_BYTES];
    assert(fread(saved, 1, sizeof saved, f) == sizeof saved && fgetc(f) == EOF);
    assert(fclose(f) == 0 && memcmp(visible, saved, sizeof saved) == 0);
    assert(!snapshot_due);
    assert(rename("Nero.frame", expected == 0x15 ? "before.frame" : "after.frame") == 0);
}

int main(void)
{
    SDL_SetMainReady();
    assert(SDL_Init(SDL_INIT_VIDEO | SDL_INIT_TIMER) == 0);
    assert(!strcmp(SDL_GetCurrentVideoDriver(), "dummy"));
    SDL_Surface *canvas = SDL_CreateRGBSurfaceWithFormat(0,NERO_WIDTH,NERO_HEIGHT,32,SDL_PIXELFORMAT_ARGB8888);
    assert(canvas);
    SDL_Renderer *r = SDL_CreateSoftwareRenderer(canvas);
    assert(r);
    SDL_Texture *t = SDL_CreateTexture(r,SDL_PIXELFORMAT_RGB24,SDL_TEXTUREACCESS_STREAMING,NERO_WIDTH,NERO_HEIGHT);
    assert(t);
    Session s = {NULL, 21, 1, 1};
    SDL_Event e = {0};
    start = SDL_GetTicks();
    nero_init_at(&app, event_log, "./");
    assert(!snapshot_open(NULL));
    assert(!snapshot_open(""));
    assert(!snapshot_open("no-slash"));
    char huge[1030];
    memset(huge, 'x', sizeof huge);
    huge[sizeof huge-2] = '/'; huge[sizeof huge-1] = 0;
    assert(!snapshot_open(huge));
    assert(snapshot_open("./"));
    picture(r,t,0x15);
    assert(!snapshot_due);
    assert(app.frame_id == 1 && app.heartbeat == 1);
    assert(present(r,t));
    assert(!fopen("Nero.frame", "rb"));
    button(&s,22,SDL_CONTROLLER_BUTTON_A,SDL_CONTROLLERBUTTONDOWN);
    assert(app.scene == NERO_MENU && !app.input_active && !snapshot_due);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.scene == NERO_SETTINGS && snapshot_due);
    tap(&s,SDL_CONTROLLER_BUTTON_DPAD_RIGHT);
    assert(app.background == 1 && !app.save_failed);
    picture(r,t,0x16);
    tap(&s,SDL_CONTROLLER_BUTTON_X);
    assert(snapshot_due && app.scene == NERO_SETTINGS && app.background == 1);
    assert(present(r,t));
    assert(!snapshot_due && remove("Nero.frame") == 0);
    nero_init_at(&app, event_log, "./");
    assert(app.background == 1);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    tap(&s,SDL_CONTROLLER_BUTTON_DPAD_LEFT);
    nero_init_at(&app,event_log,"./");
    assert(!app.background);
    nero_init_at(&app,event_log,NULL);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    tap(&s,SDL_CONTROLLER_BUTTON_DPAD_RIGHT);
    assert(!app.background && app.save_failed);
    tap(&s,SDL_CONTROLLER_BUTTON_B);
    tap(&s,SDL_CONTROLLER_BUTTON_DPAD_DOWN);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.counter == 1);
    tap(&s,SDL_CONTROLLER_BUTTON_Y);
    tap(&s,SDL_CONTROLLER_BUTTON_DPAD_RIGHT);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.scene == NERO_PLAY && app.layout == 1);
    button(&s,s.id,SDL_CONTROLLER_BUTTON_DPAD_RIGHT,SDL_CONTROLLERBUTTONDOWN);
    assert(app.input_active);
    e.type = SDL_WINDOWEVENT; e.window.event = SDL_WINDOWEVENT_FOCUS_LOST;
    route(&s, &e);
    assert(!app.input_active && !s.focused && app.scene == NERO_PAUSE);
    assert(!snapshot_due);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.scene == NERO_PAUSE);
    e.window.event = SDL_WINDOWEVENT_FOCUS_GAINED; route(&s,&e);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.scene == NERO_PLAY);
    e.type = SDL_CONTROLLERDEVICEREMOVED; e.cdevice.which = 22; route(&s,&e);
    assert(s.id == 21 && app.scene == NERO_PLAY);
    e.cdevice.which = s.id; route(&s,&e);
    assert(s.id == -1 && app.scene == NERO_PAUSE && !app.input_active);
    button(&s,21,SDL_CONTROLLER_BUTTON_A,SDL_CONTROLLERBUTTONDOWN);
    assert(app.scene == NERO_PAUSE);
    s.id = 23;
    tap(&s,SDL_CONTROLLER_BUTTON_START);
    assert(!s.running && !app.input_active);
    tap(&s,SDL_CONTROLLER_BUTTON_A);
    assert(app.scene == NERO_PAUSE);
    SDL_DestroyTexture(t); SDL_DestroyRenderer(r); SDL_FreeSurface(canvas); SDL_Quit();
    puts("PASS: SDL pixels, settings and failed save, counter, pad identity, loss of focus, reconnect, stop");
    return 0;
}
