/* Offscreen test only. Exercise the actual SDL event route and capture writer. */
#define NERO_FRAME_SOURCE "host"
#define main nero_sdl_entry
#include "../../demo/prospero.c"
#undef main
#include <assert.h>

/* WSL can adjust the wall clock backwards while the file is being written.
 * Wait on the test side only. Never edit a timestamp or repeat the input. */
static int past(unsigned long long captured_ms, Uint32 started)
{
    for (;;) {
        struct timeval tv;
        if (gettimeofday(&tv,NULL) || tv.tv_sec <= 0) return 0;
        if ((unsigned long long)tv.tv_sec*1000u + tv.tv_usec/1000u > captured_ms)
            return 1;
        if (SDL_GetTicks()-started >= 750u) return 0;
        SDL_Delay(2);
    }
}

static int paint(SDL_Renderer *r, SDL_Texture *t)
{
    static unsigned char visible[NERO_BYTES], saved[NERO_BYTES];
    static unsigned long long previous;
    char meta[512];
    Uint32 started = SDL_GetTicks();
    SDL_Delay(3);
    if (previous && !past(previous,started)) return 0;
    nero_tick(&app, 17);
    assert(snapshot_due && present(r,t));
    assert(!snapshot_due && !app.input_active);
    assert(SDL_RenderReadPixels(r,NULL,SDL_PIXELFORMAT_RGB24,visible,NERO_WIDTH*3)==0);
    FILE *f = fopen("Nero.frame","rb");
    assert(f && fgets(meta,sizeof meta,f));
    assert(fread(saved,1,sizeof saved,f)==sizeof saved && fgetc(f)==EOF);
    assert(!fclose(f) && !memcmp(visible,saved,sizeof visible));
    unsigned long long current;
    const char *stamp = strstr(meta,"\"captured_ms\":");
    assert(stamp && sscanf(stamp,"\"captured_ms\":%llu",&current)==1);
    if (current <= previous || !past(current,started)) return 0;
    previous = current;
    printf("%016llx %u\n",capture_session,(unsigned)app.frame_id);
    fflush(stdout);
    return 1;
}

int main(void)
{
    static const struct { const char *name; Uint8 code; } taps[] = {
        {"cross",SDL_CONTROLLER_BUTTON_A}, {"circle",SDL_CONTROLLER_BUTTON_B},
        {"triangle",SDL_CONTROLLER_BUTTON_Y}, {"up",SDL_CONTROLLER_BUTTON_DPAD_UP},
        {"down",SDL_CONTROLLER_BUTTON_DPAD_DOWN}, {"left",SDL_CONTROLLER_BUTTON_DPAD_LEFT},
        {"right",SDL_CONTROLLER_BUTTON_DPAD_RIGHT}
    };
    SDL_SetMainReady();
    assert(SDL_Init(SDL_INIT_VIDEO|SDL_INIT_TIMER)==0);
    assert(!strcmp(SDL_GetCurrentVideoDriver(),"dummy"));
    SDL_Surface *canvas=SDL_CreateRGBSurfaceWithFormat(0,NERO_WIDTH,NERO_HEIGHT,32,SDL_PIXELFORMAT_ARGB8888);
    assert(canvas);
    SDL_Renderer *r=SDL_CreateSoftwareRenderer(canvas);
    assert(r);
    SDL_Texture *t=SDL_CreateTexture(r,SDL_PIXELFORMAT_RGB24,SDL_TEXTUREACCESS_STREAMING,NERO_WIDTH,NERO_HEIGHT);
    assert(t);
    Session s={NULL,21,1,1};
    start=SDL_GetTicks();
    nero_init_at(&app,event_log,"./");
    assert(snapshot_open("./"));
    int ok=paint(r,t);
    char line[64];
    while (ok && fgets(line,sizeof line,stdin)) {
        unsigned id;
        char name[12], extra;
        if (sscanf(line,"%u %11s %c",&id,name,&extra)!=2 || id!=app.frame_id) return 2;
        size_t j=0;
        while (j<SDL_arraysize(taps) && strcmp(name,taps[j].name)) ++j;
        if (j==SDL_arraysize(taps)) return 3;
        SDL_Event e={0};
        e.cbutton.which=s.id;
        e.cbutton.button=taps[j].code;
        e.type=SDL_CONTROLLERBUTTONDOWN;
        route(&s,&e);
        e.type=SDL_CONTROLLERBUTTONUP;
        route(&s,&e);
        ok=paint(r,t);
    }
    if (!ok) event_log("capture_clock_timeout");
    nero_release_all(&app);
    assert(!app.input_active);
    SDL_DestroyTexture(t);
    SDL_DestroyRenderer(r);
    SDL_FreeSurface(canvas);
    SDL_Quit();
    return ok ? 0 : 4;
}
