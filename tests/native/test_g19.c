/* PC GL readback test. This code is never linked into the target. */
#define NERO_FRAME_SOURCE "host"
#define NERO_G19 1
#define NERO_DISPLAY_TAG 1
#ifndef NERO_BUILD
#define NERO_BUILD "746573742d676c31"
#endif
#define main nero_sdl_entry
#include "../../demo/prospero.c"
#undef main
#include <assert.h>

static uint8_t framebuffer[1920 * 1080 * 3];
static uint8_t reference[NERO_BYTES];

static void check(DisplayGL *d, SDL_Window *w, const char *name)
{
    nero_tick(&app, 17);
    /* Rendering advances the on-screen frame number. Compare the same tick. */
    Nero expected = app;
    nero_render(&expected, reference);
    assert(display_stamp(reference, expected.frame_id));
    assert(display_draw(d));
    assert(app.frame_id == expected.frame_id);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, 1920, 1080, GL_RGB, GL_UNSIGNED_BYTE, framebuffer);
    assert(glGetError() == GL_NO_ERROR);
    for (unsigned y = 0; y < 1080; ++y) {
        for (unsigned x = 0; x < 1920; ++x) {
            const uint8_t *actual = framebuffer + ((1079-y)*1920+x)*3;
            const uint8_t *wanted = reference + ((y/4)*480+x/4)*3;
            if (memcmp(actual, wanted, 3)) {
                fprintf(stderr, "Mismatch: %s at %u,%u\n", name, x, y);
                exit(1);
            }
        }
    }
    FILE *f = fopen(name, "wbx");
    assert(f && fprintf(f,"P6\n1920 1080\n255\n") > 0);
    for (int y=1079; y>=0; --y)
        assert(fwrite(framebuffer + y*1920*3, 1, 1920*3, f) == 1920*3);
    assert(fclose(f) == 0);
    assert(display_present(d, w));
    printf("PASS %s: 1920x1080 exact; frame=%u\n",name,(unsigned)expected.frame_id);
}

int main(void)
{
    SDL_SetMainReady();
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_TIMER)) goto failed;
    SDL_Window *window = display_window();
    DisplayGL d = {0};
    if (!window || !display_open(&d, window)) goto failed;
    assert((SDL_GetWindowFlags(window) & (SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE)) == SDL_WINDOW_OPENGL);
    printf("Host GL: %s | %s | %s\n", NERO_BUILD, glGetString(GL_RENDERER), glGetString(GL_VERSION));
    /* Run in a new evidence directory. Never overwrite an existing save. */
    FILE *prefs = fopen("settings.dat", "wbx");
    assert(prefs && fclose(prefs) == 0);
    nero_init(&app, NULL);
    check(&d, window, "menu.ppm");
    nero_action(&app, "cross");
    assert(app.scene == NERO_SETTINGS);
    check(&d, window, "settings.ppm");
    nero_action(&app, "right");
    assert(app.background == 1 && !app.save_failed);
    check(&d, window, "lagoon.ppm");
    Nero restored;
    nero_init(&restored, NULL);
    assert(restored.background == 1);
    nero_action(&app, "circle");
    nero_action(&app, "down");
    nero_action(&app, "cross");
    assert(app.counter == 1 && app.scene == NERO_MENU);
    check(&d, window, "counter.ppm");
    display_close(&d);
    assert(!d.context && !d.reader && !d.texture);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
failed:
    fprintf(stderr, "GL setup: %s\n", SDL_GetError());
    SDL_Quit();
    return 1;
}