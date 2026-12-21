#include "../native/nero.h"
#include <stdio.h>
#include <string.h>
#include <time.h>

static uint8_t pixels[NERO_BYTES];

static void log_event(const char *event)
{
    fprintf(stderr, "nero: %s\n", event);
}

static uint64_t now_ms(void)
{
#ifdef NERO_TEST_STEP
    static uint64_t tick;
    return tick += 17u;
#else
    struct timespec t;
    if (timespec_get(&t, TIME_UTC) != TIME_UTC) return 0;
    return (uint64_t)t.tv_sec * 1000u + (uint64_t)t.tv_nsec / 1000000u;
#endif
}

static int write_frame(void)
{
    FILE *f = fopen("frame.ppm", "wb");
    int ok;
    if (!f) return 0;
    ok = fprintf(f, "P6\n480 270\n255\n") > 0 &&
         fwrite(pixels, 1, sizeof pixels, f) == sizeof pixels;
    if (fclose(f) != 0) ok = 0;
    return ok;
}

int main(void)
{
    Nero app;
    char line[64];
    uint64_t last = now_ms();
    nero_init(&app, log_event);
    while (fgets(line, sizeof line, stdin)) {
        uint64_t now = now_ms();
        uint64_t delta = now >= last ? now-last : 0;
        last = now;
        if (!strchr(line, '\n') && !feof(stdin)) {
            int c;
            while ((c = fgetc(stdin)) != '\n' && c != EOF) { }
            line[0] = '\0';
        }
        line[strcspn(line, "\r\n")] = '\0';
        if (!strcmp(line, "quit")) break;
        nero_tick(&app, delta > UINT32_MAX ? UINT32_MAX : (uint32_t)delta);
        nero_action(&app, line);
        nero_render(&app, pixels);
        if (!write_frame()) {
            log_event("frame_write_error");
            nero_release_all(&app);
            return 1;
        }
        printf("{\"frame_id\":%lu,\"scene\":\"%s\",\"background\":%u,"
               "\"counter\":%lu,\"stars\":%u,\"heartbeat\":%lu,\"fps\":%lu,"
               "\"layout\":%u,\"source\":\"host\"}\n",
               (unsigned long)app.frame_id, nero_scene(&app), app.background,
               (unsigned long)app.counter, app.stars, (unsigned long)app.heartbeat,
               (unsigned long)app.fps, app.layout);
        if (fflush(stdout) != 0) {
            nero_release_all(&app);
            return 1;
        }
    }
    nero_release_all(&app);
    return ferror(stdin) ? 1 : 0;
}
