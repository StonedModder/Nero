#ifndef NERO_H
#define NERO_H

#include <stdint.h>

#define NERO_WIDTH 480
#define NERO_HEIGHT 270
#define NERO_BYTES (NERO_WIDTH * NERO_HEIGHT * 3)
#define NERO_COLS 12
#define NERO_ROWS 7
#define NERO_WATCHDOG_MS 3000u

typedef enum {
    NERO_MENU, NERO_SETTINGS, NERO_GAME_MENU, NERO_PLAY,
    NERO_PAUSE, NERO_VICTORY
} NeroScene;

typedef void (*NeroLog)(const char *event);

typedef struct {
    NeroScene scene;
    unsigned selected, background, layout, stars;
    uint32_t counter, frame_id, heartbeat, fps;
    uint32_t idle_ms, sample_ms, sample_frames, phase;
    int hero_x, hero_y;
    char board[NERO_ROWS][NERO_COLS];
    int input_active, save_failed;
    char settings[1024];
    NeroLog log;
} Nero;

void nero_init(Nero *app, NeroLog log);
void nero_init_at(Nero *app, NeroLog log, const char *app_folder);
void nero_tick(Nero *app, uint32_t elapsed_ms);
void nero_release_all(Nero *app);
void nero_action(Nero *app, const char *action);
void nero_render(Nero *app, uint8_t *rgb);
const char *nero_scene(const Nero *app);

#endif
