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

typedef enum {
    NERO_NAVIGATE, NERO_CONFIRM, NERO_BACK, NERO_PICKUP, NERO_COMPLETE, NERO_ERROR
} NeroCue;
/* Optional synchronous notification. The owner supplies any playback. */
typedef void (*NeroFeedback)(void *context, NeroCue cue);
typedef struct {
    NeroFeedback send;
    void *context;
    int muted;
} NeroEvents;

typedef enum { NERO_SUNSET, NERO_TIDE, NERO_ALPINE } NeroPalette;
typedef struct {
    const char *title;
    const char *items[3];
    const char *hints[3];
    NeroPalette palette;
    int still;
} NeroMenu;
/* Caller owns a NERO_BYTES RGB buffer. Labels: 1..11, hints: 1..30.
 * Supported: Latin A-Z, digits, space, dash, period and slash. */
int nero_draw_menu(uint8_t *rgb, const NeroMenu *menu, unsigned index, uint32_t tick);
int nero_navigate(unsigned *index, const char *action, const NeroEvents *events);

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
    NeroEvents events;
    int reduce_motion;
} Nero;

void nero_init(Nero *app, NeroLog log);
void nero_init_at(Nero *app, NeroLog log, const char *app_folder);
void nero_tick(Nero *app, uint32_t elapsed_ms);
void nero_release_all(Nero *app);
void nero_action(Nero *app, const char *action);
const char *nero_focus(const Nero *app);
void nero_render(Nero *app, uint8_t *rgb);
const char *nero_scene(const Nero *app);

#endif
