#include "nero.h"
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

#define INK 0x15181Fu
#define PANEL 0x252A34u
#define RED 0xE54451u
#define WHITE 0xF6F5F3u
#define MUTED 0xAFBACCu
#define FLOOR 0x222936u
#define WALL 0x59667Cu
#define STAR 0xFFCE45u
#define HERO 0x5CF0CDu
#define WIN 0x6DF07Au

static const char maps[2][NERO_ROWS][NERO_COLS + 1] = {
    {
        "P..#....*...",
        ".#.#.####.#.",
        ".#...#....#.",
        ".###.#.##...",
        "...#...#..#*",
        ".#...###..#.",
        "*..#........"
    }, {
        "*....#.....*",
        ".###.#.####.",
        "...#...#....",
        "##.###.#.##.",
        "...#...#..#.",
        ".#...###..#.",
        "P..#....*..."
    }
};

static void report(Nero *a, const char *event)
{
    if (a->log) a->log(event);
}

const char *nero_scene(const Nero *a)
{
    static const char *const names[] = {
        "menu", "settings", "game_menu", "play", "pause", "victory"
    };
    return names[a->scene];
}

void nero_init(Nero *a, NeroLog log)
{
    nero_init_at(a, log, "");
}

void nero_init_at(Nero *a, NeroLog log, const char *app_folder)
{
    FILE *f;
    memset(a, 0, sizeof *a);
    a->log = log;
    if (app_folder && strlen(app_folder) <= sizeof a->settings - sizeof "settings.dat")
        snprintf(a->settings, sizeof a->settings, "%ssettings.dat", app_folder);
    else report(a, "settings_unavailable");
    f = *a->settings ? fopen(a->settings, "rb") : NULL;
    if (f) {
        int value = fgetc(f);
        if (value == '1' && fgetc(f) == EOF && !ferror(f)) a->background = 1;
        fclose(f);
    }
    report(a, "ready");
}

static void save_background(Nero *a)
{
    char tmp[sizeof a->settings + 5];
    snprintf(tmp, sizeof tmp, "%s.tmp", a->settings);
    FILE *f = *a->settings ? fopen(tmp, "wb") : NULL;
    int ok = 0;
    if (f) {
        ok = fputc(a->background ? '1' : '0', f) != EOF;
        if (fclose(f) != 0) ok = 0;
#ifdef _WIN32
        if (ok && !MoveFileExA(tmp, a->settings, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) ok = 0;
#else
        if (ok && rename(tmp, a->settings) != 0) ok = 0;
#endif
        if (!ok) remove(tmp);
    }
    a->save_failed = !ok;
    if (!ok) a->background ^= 1u;
    report(a, ok ? "settings_saved" : "settings_write_error");
}

void nero_release_all(Nero *a)
{
    a->input_active = 0;
    a->idle_ms = 0;
}

void nero_tick(Nero *a, uint32_t ms)
{
    uint64_t total = (uint64_t)a->sample_ms + ms;
    a->heartbeat++;
    a->phase = (a->phase + 1u + (ms / 24u) % 480u) % 480u;
    if (a->input_active) {
        if (ms >= NERO_WATCHDOG_MS - a->idle_ms) {
            nero_release_all(a);
            report(a, "watchdog_release");
        } else a->idle_ms += ms;
    }
    if (total >= 1000u) {
        a->fps = (uint32_t)((uint64_t)a->sample_frames * 1000u / total);
        a->sample_frames = 0;
        a->sample_ms = 0;
    } else a->sample_ms = (uint32_t)total;
}

static void start_game(Nero *a)
{
    int x, y;
    a->stars = 0;
    for (y = 0; y < NERO_ROWS; ++y) {
        for (x = 0; x < NERO_COLS; ++x) {
            char cell = maps[a->layout][y][x];
            if (cell == 'P') {
                a->hero_x = x;
                a->hero_y = y;
                cell = '.';
            }
            a->board[y][x] = cell;
        }
    }
    a->scene = NERO_PLAY;
    report(a, "game_started");
}

static void move_hero(Nero *a, int dx, int dy)
{
    int x = a->hero_x + dx, y = a->hero_y + dy;
    if (x < 0 || y < 0 || x >= NERO_COLS || y >= NERO_ROWS ||
        a->board[y][x] == '#') return;
    a->hero_x = x;
    a->hero_y = y;
    if (a->board[y][x] == '*') {
        a->board[y][x] = '.';
        ++a->stars;
        report(a, "star_collected");
        if (a->stars == 3) {
            a->scene = NERO_VICTORY;
            report(a, "victory");
        }
    }
}

void nero_action(Nero *a, const char *s)
{
    int cross = !strcmp(s, "cross"), circle = !strcmp(s, "circle");
    int dx = (!strcmp(s, "right")) - (!strcmp(s, "left"));
    int dy = (!strcmp(s, "down")) - (!strcmp(s, "up"));
    if (!strcmp(s, "observe") || !strcmp(s, "tick")) return;
    if (!strcmp(s, "release") || !strcmp(s, "disconnect")) {
        nero_release_all(a);
        report(a, "released");
        return;
    }
    if (!strcmp(s, "triangle")) {
        nero_release_all(a);
        a->scene = NERO_GAME_MENU;
        a->stars = 0;
        report(a, "game_menu");
        return;
    }
    if (!cross && !circle && !dx && !dy) {
        report(a, "unknown_action");
        return;
    }
    /* Inputs are discrete edges. No movement is repeated by the tick. */
    a->input_active = 1;
    a->idle_ms = 0;
    switch (a->scene) {
    case NERO_MENU:
        if (dy) a->selected = (a->selected + (dy > 0 ? 1u : 2u)) % 3u;
        if (cross) {
            if (a->selected == 0) a->scene = NERO_SETTINGS;
            else if (a->selected == 1) ++a->counter;
            else a->scene = NERO_GAME_MENU;
        }
        break;
    case NERO_SETTINGS:
        if (dx || cross) {
            a->background ^= 1u;
            save_background(a);
        }
        if (circle) a->scene = NERO_MENU;
        break;
    case NERO_GAME_MENU:
        if (dx) a->layout = dx > 0 ? 1u : 0u;
        if (cross) start_game(a);
        if (circle) a->scene = NERO_MENU;
        break;
    case NERO_PLAY:
        if (circle) a->scene = NERO_PAUSE;
        else if (dx || dy) move_hero(a, dx, dy);
        break;
    case NERO_PAUSE:
        if (cross || circle) a->scene = NERO_PLAY;
        break;
    case NERO_VICTORY:
        if (cross || circle) {
            a->scene = NERO_GAME_MENU;
            a->stars = 0;
        }
        break;
    }
    report(a, nero_scene(a));
}

/* Five octal rows per glyph, three bits per row. */
static const uint16_t glyphs[] = {
    075557, 026227, 071747, 071717, 055711,
    074717, 074757, 071222, 075757, 075717,
    025755, 065656, 074447, 065556, 074647, 074644,
    074557, 055755, 072227, 011157, 055655, 044447,
    057755, 065555, 075557, 075744, 075573, 075765,
    074717, 072222, 055557, 055552, 055775, 055255,
    055222, 071247
};

static void rect(uint8_t *p, int x, int y, int w, int h, uint32_t c)
{
    int i, j;
    for (j = y; j < y+h; ++j) {
        if (j < 0 || j >= NERO_HEIGHT) continue;
        for (i = x; i < x+w; ++i) {
            uint8_t *q;
            if (i < 0 || i >= NERO_WIDTH) continue;
            q = p + (j*NERO_WIDTH+i)*3;
            q[0] = (uint8_t)(c >> 16);
            q[1] = (uint8_t)(c >> 8);
            q[2] = (uint8_t)c;
        }
    }
}

static void text(uint8_t *p, int x, int y, int scale, uint32_t color, const char *s)
{
    for (; *s; ++s, x += 4*scale) {
        unsigned bits = 0;
        int k;
        if (*s >= '0' && *s <= '9') bits = glyphs[*s-'0'];
        else if (*s >= 'A' && *s <= 'Z') bits = glyphs[10+*s-'A'];
        else if (*s == '/') bits = 011244;
        else if (*s == '-') bits = 000700;
        for (k = 0; k < 15; ++k)
            if (bits & (1u << (14-k)))
                rect(p, x+k%3*scale, y+k/3*scale, scale, scale, color);
    }
}

static void number(uint8_t *p, int x, int y, int scale, uint32_t n, uint32_t c)
{
    char buf[16];
    snprintf(buf, sizeof buf, "%lu", (unsigned long)n);
    text(p, x, y, scale, c, buf);
}

static void backdrop(const Nero *a, uint8_t *p)
{
    int i;
    rect(p, 0, 0, 480, 270, a->background ? 0x162B32u : INK);
    for (i = 0; i < 16; ++i) {
        int x = ((int)a->phase + i*31) % 496 - 16;
        int y = 12 + (i*47)%238;
        rect(p, x, y, 14, 2, a->background ? 0x31525Au : 0x30343Fu);
    }
    rect(p, 20, 17, 5, 22, RED);
    text(p, 34, 18, 4, WHITE, "NERO");
    text(p, 112, 24, 2, MUTED, "STAR TRAIL");
    rect(p, 20, 235, 440, 1, 0x49515Fu);
    text(p, 22, 246, 2, MUTED, "FPS");
    number(p, 56, 246, 2, a->fps, WHITE);
    text(p, 165, 246, 2, MUTED, "BEAT");
    number(p, 207, 246, 2, a->heartbeat, HERO);
    text(p, 324, 246, 2, MUTED, "FRAME");
    number(p, 371, 246, 2, a->frame_id, WHITE);
}

static void menu(const Nero *a, uint8_t *p)
{
    static const char *const labels[] = {"SETTINGS", "COUNTER", "STAR TRAIL"};
    unsigned i;
    for (i = 0; i < 3; ++i) {
        int y = 62 + (int)i*47;
        rect(p, 20, y, 170, 38, i == a->selected ? RED : PANEL);
        if (i == a->selected) rect(p, 20, y, 4, 38, WHITE);
        text(p, 34, y+12, 3, WHITE, labels[i]);
    }
    rect(p, 204, 62, 256, 132, PANEL);
    rect(p, 204, 62, 256, 3, RED);
    if (a->scene == NERO_SETTINGS || a->selected == 0) {
        text(p, 220, 81, 2, MUTED, "BACKGROUND");
        text(p, 220, 111, 4, WHITE, a->background ? "LAGOON" : "CHARCOAL");
        text(p, 220, 162, 2, a->save_failed ? STAR : HERO,
             a->save_failed ? "NOT SAVED  TRY AGAIN" :
             a->scene == NERO_SETTINGS ? "LEFT RIGHT TOGGLE" : "CROSS TO EDIT");
    } else if (a->selected == 1) {
        text(p, 220, 81, 2, MUTED, "COUNT");
        number(p, 260, 116, 5, a->counter, WHITE);
        text(p, 220, 162, 2, HERO, "CROSS TO ADD");
    } else {
        text(p, 220, 87, 3, STAR, "STAR TRAIL");
        text(p, 220, 124, 2, WHITE, "TWO MAPS  THREE STARS");
        text(p, 220, 162, 2, HERO, "CROSS TO OPEN");
    }
    text(p, 22, 211, 2, MUTED, a->scene == NERO_SETTINGS ? "CIRCLE BACK" : "UP DOWN SELECT    TRIANGLE GAME");
}

static void game_menu(const Nero *a, uint8_t *p)
{
    int i;
    text(p, 22, 59, 4, STAR, "STAR TRAIL");
    for (i = 0; i < 2; ++i) {
        int x = 22 + i*222;
        rect(p, x, 101, 212, 75, (unsigned)i == a->layout ? RED : PANEL);
        text(p, x+15, 116, 3, WHITE, i ? "1  SWITCHBACK" : "0  PASSAGE");
        text(p, x+15, 150, 2, WHITE, i ? "THE LONG WAY" : "FIRST LIGHT");
    }
    text(p, 22, 193, 2, HERO, "LEFT RIGHT SELECT   CROSS START");
    text(p, 22, 214, 2, MUTED, "COLLECT THREE STARS   CIRCLE BACK");
}

static void board(const Nero *a, uint8_t *p)
{
    int x, y;
    rect(p, 0, 0, 480, 270, INK);
    text(p, 48, 10, 2, WHITE, "STAR TRAIL");
    text(p, 181, 10, 2, MUTED, "MAP");
    number(p, 215, 10, 2, a->layout, WHITE);
    text(p, 302, 10, 2, STAR, "STARS");
    number(p, 359, 10, 2, a->stars, STAR);
    text(p, 369, 10, 2, STAR, "/3");
    for (y = 0; y < NERO_ROWS; ++y) {
        for (x = 0; x < NERO_COLS; ++x) {
            int px = 48 + 32*x, py = 30 + 32*y;
            char cell = a->board[y][x];
            rect(p, px+1, py+1, 30, 30, FLOOR);
            if (cell == '#') {
                rect(p, px+2, py+2, 28, 28, WALL);
                rect(p, px+2, py+2, 28, 3, 0x78879Du);
                rect(p, px+2, py+27, 28, 3, 0x414D61u);
            } else if (cell == '*') {
                int r = 8 + (int)((a->phase/5u)%3u);
                rect(p, px+16-r, py+14, 2*r+1, 5, STAR);
                rect(p, px+14, py+16-r, 5, 2*r+1, STAR);
                rect(p, px+11, py+11, 11, 11, STAR);
            }
            if (x == a->hero_x && y == a->hero_y) {
                rect(p, px+6, py+6, 21, 21, HERO);
                rect(p, px+9, py+10, 4, 4, INK);
                rect(p, px+20, py+10, 4, 4, INK);
                rect(p, px+11, py+22, 11, 2, 0x278E82u);
            }
        }
    }
    if (a->scene == NERO_PAUSE) {
        rect(p, 105, 99, 270, 74, INK);
        rect(p, 105, 99, 270, 3, RED);
        text(p, 190, 113, 4, WHITE, "PAUSED");
        text(p, 132, 149, 2, HERO, "CROSS RESUME   OPTIONS STOP");
    } else if (a->scene == NERO_VICTORY) {
        rect(p, 0, 0, 480, 28, 0x17382Du);
        rect(p, 4, 4, 12, 12, WIN);
        text(p, 48, 6, 3, WIN, "VICTORY");
        text(p, 180, 9, 2, WHITE, "3/3 STARS   CROSS TO RETURN");
    }
    const char *footer = a->scene == NERO_PAUSE ? "CIRCLE RESUME   TRIANGLE MAPS" :
                         a->scene == NERO_VICTORY ? "CIRCLE MAPS   TRIANGLE MAPS" :
                         "CIRCLE PAUSE   TRIANGLE MAPS";
    text(p, 48, 257, 2, MUTED, footer);
}

void nero_render(Nero *a, uint8_t *rgb)
{
    ++a->frame_id;
    ++a->sample_frames;
    if (a->scene >= NERO_PLAY) board(a, rgb);
    else {
        backdrop(a, rgb);
        if (a->scene == NERO_GAME_MENU) game_menu(a, rgb);
        else menu(a, rgb);
    }
}
