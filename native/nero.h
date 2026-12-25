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

/* App-local input. The masks are stable on the private title channel. */
typedef enum {
    NP_CROSS = 1u, NP_CIRCLE = 2u, NP_TRIANGLE = 4u, NP_SQUARE = 8u,
    NP_UP = 16u, NP_DOWN = 32u, NP_LEFT = 64u, NP_RIGHT = 128u,
    NP_L1 = 256u, NP_R1 = 512u, NP_L3 = 1024u, NP_R3 = 2048u,
    NP_OPTIONS = 4096u, NP_CREATE = 8192u, NP_TOUCHPAD = 16384u, NP_PS = 32768u
} NeroButton;

typedef struct {
    uint16_t buttons;
    int lx, ly, rx, ry;  /* -100..100, positive right/down */
    uint8_t l2, r2;      /* 0..255 */
    uint16_t hold_ms;    /* 1..2000 */
} NeroPad;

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
    NeroPad pad;
} Nero;

/* Start one gesture. Observe app->pad until release. Returns zero on invalid input. */
int nero_pad_begin(Nero *app, NeroPad state);

void nero_init(Nero *app, NeroLog log);
void nero_init_at(Nero *app, NeroLog log, const char *app_folder);
void nero_tick(Nero *app, uint32_t elapsed_ms);
void nero_release_all(Nero *app);
void nero_action(Nero *app, const char *action);
const char *nero_focus(const Nero *app);
void nero_render(Nero *app, uint8_t *rgb);
const char *nero_scene(const Nero *app);

#endif