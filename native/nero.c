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
#define MUTED 0xC3CEDFu
#define GAME_INK 0xAFBACCu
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
    a->pad = (NeroPad){0};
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

static void cue(const NeroEvents *events, NeroCue value)
{
    if (events && !events->muted && events->send)
        events->send(events->context, value);
}

int nero_navigate(unsigned *index, const char *action, const NeroEvents *events)
{
    if (!index || *index >= 3 || !action) return 0;
    if (!strcmp(action, "up") || !strcmp(action, "down")) {
        *index = (*index + (action[0] == 'u' ? 2u : 1u)) % 3u;
        cue(events, NERO_NAVIGATE);
    } else if (!strcmp(action, "cross")) cue(events, NERO_CONFIRM);
    else if (!strcmp(action, "circle")) cue(events, NERO_BACK);
    else return 0;
    return 1;
}

static const char *const rows[] = {"Settings", "Counter", "Play"};
static const char *const routes[] = {"Passage", "Switchback"};

const char *nero_focus(const Nero *a)
{
    if (!a) return NULL;
    switch (a->scene) {
    case NERO_MENU: return a->selected < 3 ? rows[a->selected] : NULL;
    case NERO_SETTINGS: return "Background";
    case NERO_GAME_MENU: return a->layout < 2 ? routes[a->layout] : NULL;
    case NERO_PAUSE: return "Resume";
    case NERO_VICTORY: return "Maps";
    default: return NULL;
    }
}

static void act(Nero *a, const char *s)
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
        if (dy) nero_navigate(&a->selected, s, NULL);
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

void nero_action(Nero *a, const char *s)
{
    NeroScene scene = a->scene;
    unsigned selected = a->selected, layout = a->layout, stars = a->stars;
    uint32_t count = a->counter;
    int x = a->hero_x, y = a->hero_y;
    act(a, s);
    if (a->scene == NERO_VICTORY && scene == NERO_PLAY) cue(&a->events, NERO_COMPLETE);
    else if (a->stars > stars) cue(&a->events, NERO_PICKUP);
    else if (scene != a->scene)
        cue(&a->events, !strcmp(s, "circle") || scene == NERO_VICTORY ? NERO_BACK : NERO_CONFIRM);
    else if (scene == NERO_SETTINGS && (!strcmp(s, "left") || !strcmp(s, "right") || !strcmp(s, "cross")))
        cue(&a->events, a->save_failed ? NERO_ERROR : NERO_CONFIRM);
    else if (count != a->counter) cue(&a->events, NERO_CONFIRM);
    else if (a->selected != selected || layout != a->layout || x != a->hero_x || y != a->hero_y)
        cue(&a->events, NERO_NAVIGATE);
}

/* One navigation edge for Star Trail; the full gesture stays available
 * to application code, including chords not bound to a demo action. */
static const char *pad_edge(const Nero *a, NeroPad p)
{
    unsigned b = p.buttons;
    if (b & NP_CIRCLE) return "circle";
    if (b & NP_TRIANGLE) return "triangle";
    if ((b & NP_OPTIONS) && (a->scene == NERO_PLAY || a->scene == NERO_PAUSE)) return "circle";
    if (b & NP_CROSS) return "cross";
    if (b & NP_UP) return "up";
    if (b & NP_DOWN) return "down";
    if (b & NP_LEFT) return "left";
    if (b & NP_RIGHT) return "right";
    if ((b & NP_L1) || p.l2 >= 128) return "left";
    if ((b & NP_R1) || p.r2 >= 128) return "right";
    int x = (p.lx <= -40 || p.lx >= 40) ? p.lx : p.rx;
    int y = (p.ly <= -40 || p.ly >= 40) ? p.ly : p.ry;
    if ((y < 0 ? -y : y) > (x < 0 ? -x : x) && (y <= -40 || y >= 40))
        return y < 0 ? "up" : "down";
    if (x <= -40 || x >= 40) return x < 0 ? "left" : "right";
    return NULL;
}

int nero_pad_begin(Nero *a, NeroPad p)
{
    if (!a || a->pad.hold_ms || !p.hold_ms || p.hold_ms > 2000 ||
        p.lx < -100 || p.lx > 100 || p.ly < -100 || p.ly > 100 ||
        p.rx < -100 || p.rx > 100 || p.ry < -100 || p.ry > 100 ||
        ((p.buttons & NP_UP) && (p.buttons & NP_DOWN)) ||
        ((p.buttons & NP_LEFT) && (p.buttons & NP_RIGHT)) ||
        !(p.buttons || p.lx || p.ly || p.rx || p.ry || p.l2 || p.r2)) return 0;
    const char *edge = pad_edge(a, p);
    if (edge) nero_action(a, edge);
    a->pad = p;
    a->input_active = 1;
    a->idle_ms = 0;
    return 1;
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

/* Seven-row display lettering. Five columns per glyph, top bit at the cap. */
static const uint8_t face[][5] = {
    {63,72,72,72,63},{127,73,73,73,54},{62,65,65,65,34},
    {127,65,65,65,62},{127,73,73,73,65},{127,72,72,72,64},
    {62,65,65,73,46},{127,8,8,8,127},{65,65,127,65,65},
    {2,1,65,126,64},{127,8,20,34,65},{127,1,1,1,1},
    {127,32,16,32,127},{127,32,16,8,127},{62,65,65,65,62},
    {127,72,72,72,48},{62,65,69,66,61},{127,72,76,74,49},
    {50,73,73,73,38},{64,64,127,64,64},{126,1,1,1,126},
    {124,2,1,2,124},{126,1,6,1,126},{99,20,8,20,99},
    {96,16,15,16,96},{67,69,73,81,97},
    {62,69,73,81,62},{0,33,127,1,0},{33,67,69,73,49},
    {66,65,81,105,70},{12,20,36,127,4},{114,81,81,81,78},
    {62,73,73,73,6},{64,71,72,80,96},{54,73,73,73,54},
    {48,73,73,73,62},{8,8,8,8,8},{1,6,8,48,64},{0,0,1,0,0}
};

static int matrix(char c)
{
    if (c >= 'a' && c <= 'z') return c-'a';
    if (c >= 'A' && c <= 'Z') return c-'A';
    if (c >= '0' && c <= '9') return 26+c-'0';
    return c == '-' ? 36 : c == '/' ? 37 : c == '.' ? 38 : -1;
}

static int fits(const char *s, int limit)
{
    int seen = 0;
    if (!s) return 0;
    while (*s) {
        if (!limit--) return 0;
        if (matrix(*s) >= 0) seen = 1;
        else if (*s != ' ') return 0;
        ++s;
    }
    return seen;
}

static void label(uint8_t *p, int x, int y, int scale, unsigned c, const char *s)
{
    for (; *s; ++s, x += 6*scale) {
        int g = matrix(*s);
        if (g < 0) continue;
        for (int i = 0; i < 5; ++i)
            for (int j = 0; j < 7; ++j)
                if (face[g][i] & (64 >> j))
                    rect(p, x+i*scale, y+j*scale, scale, scale, c);
    }
}

static unsigned shade(unsigned a, unsigned b, int t)
{
    unsigned v = 0;
    if (t <= 0) return a;
    if (t >= 256) return b;
    for (int i = 0; i < 24; i += 8) {
        unsigned lo = (a >> i) & 255, hi = (b >> i) & 255;
        v |= ((lo*(256-t) + hi*t) >> 8) << i;
    }
    return v;
}

static void disc(uint8_t *p, int x, int y, int r, unsigned c)
{
    int half = r;
    for (int j = 0; j <= r; ++j) {
        while (half*half + j*j > r*r) --half;
        rect(p, x-half, y-j, 2*half+1, 1, c);
        if (j) rect(p, x-half, y+j, 2*half+1, 1, c);
    }
}

static void spark(uint8_t *p, int x, int y, int r, unsigned c)
{
    for (int j = -r; j <= r; ++j) {
        int d = r - (j < 0 ? -j : j);
        int h = d*d*d/(r*r);
        rect(p, x-h, y+j, 2*h+1, 1, c);
    }
}

typedef struct { unsigned ink, sky, light, sun, ridge, hill, shadow, accent; } Paint;
static const Paint paints[] = {
    {INK,0x2D294B,0xFF906E,0xFFE3A9,0xB95360,0x573450,0x241E34,RED},
    {0x162B32,0x0C284B,0x60DFC9,0xD3FFF2,0x347B89,0x1F5364,0x102B3D,0xF5BF69},
    {0x181732,0x232040,0xC4B1FF,0xFFF3F9,0x735C9D,0x463D7A,0x1E1D41,0xDE9BFF}
};

static void pine(uint8_t *p, int x, int y, int h, unsigned c)
{
    rect(p, x, y-h, 1, h+2, c);
    for (int j = 2; j < h; ++j) {
        int d = (j + (j%6)*2)/6;
        rect(p, x-d, y-h+j, 1+2*d, 1, c);
    }
}

/* The horizon is a set of drawn contours, not a bundled bitmap. */
static void horizon(uint8_t *p, NeroPalette theme, unsigned phase)
{
    const Paint *t = paints+theme;
    static const int layers[3][16] = {
        {121,117,123,116,105,122,97,105,111,96,106,114,100,105,82,101},
        {122,125,122,134,118,135,140,127,137,112,120,138,125,118,124,107},
        {163,167,156,163,175,171,175,161,149,139,141,139,148,146,128,119}
    };
    const unsigned colors[] = {t->ridge,t->hill,t->shadow};
    rect(p,0,0,480,270,t->ink);
    for (int y = 0; y < 187; ++y) {
        int k = y * 2 + (y*y)/200;
        rect(p,135,y,345,1,shade(t->sky,t->light,k));
    }
    for (int i = 0; i < 47; ++i) {
        int x = 181+(i*127)%295, y = 7+i*i*7%65;
        spark(p,x,y,i%11 ? 1 : 3, shade(t->sky,t->sun,80+((i*13+(int)phase/6)%130)));
    }
    /* Long exposure arc and a single moving meteor. */
    for (int j = 0; j < 34; ++j) {
        int x = 241+(int)(phase/5)%96-j;
        rect(p,x,19+(343-x)/3,1,1,shade(t->sky,t->sun,250-7*j));
    }
    disc(p,350,77,35,t->sun);
    if (theme == NERO_TIDE) {
        for (int y = 42; y <= 100; ++y) {
            int dx = 0, dy = y-65;
            while (dx*dx+dy*dy < 32*32) ++dx;
            if (dx) rect(p,362-dx,y,2*dx,1,shade(t->sky,t->light,y*2+y*y/200));
        }
    }
    for (int i = 0; i < 12; ++i) {
        int x = 194 + (i*89)%260, y = 71 + (i*17)%31;
        rect(p,x,y,12+i*2,1,i%2 ? t->light : t->sun);
    }
    for (int k = 0; k < 3; ++k) {
        for (int x = 135; x < 480; ++x) {
            int i = x/30-1, w = x%30;
            int y = (layers[k][i]*(30-w) + layers[k][i+1]*w)/30;
            y += (x*17/7+x/4)%4 - 1;
            rect(p,x,y,1,187-y,colors[k]);
            if (k == 0 && w < 15) rect(p,x,y,1,(17-w)/3,shade(t->ridge,t->light,120));
            if (k == 2 && (x < 331 || x > 409) && x%9 == 1)
                pine(p,x,y,6+((x*53)%18)+(x>443 ? 22 : 0),t->shadow);
        }
    }
    /* Observatory: lit shutter, copper dome and the cliff stairs. */
    rect(p,340,130,62,13,t->shadow);
    disc(p,372,111,23,t->shadow);
    disc(p,370,110,21,t->ridge);
    disc(p,376,110,20,t->hill);
    rect(p,366,88,6,24,t->shadow);
    rect(p,367,88,1,23,t->sun);
    rect(p,345,110,54,5,t->shadow);
    rect(p,349,115,46,19,t->shadow);
    rect(p,349,115,12,16,t->ridge);
    rect(p,349,115,2,16,t->light);
    for (int i=0;i<7;++i) rect(p,353+i*6,119,3,5,i%3 ? t->sun : t->light);
    rect(p,400,99,1,34,t->shadow);
    rect(p,399,97,3,3,WHITE);
    for (int i=0;i<12;++i) rect(p,337-i*4,131+i*2,5,2,i%2 ? t->hill : t->ridge);
    for (int x=135;x<480;++x) {
        int y = 176-((x-320)*(x-320))/1050;
        if (x%17 == 0 && (x < 260 || x > 409)) pine(p,x,y,18+x%24,t->ink);
        rect(p,x,y,1,188-y,t->ink);
    }
    /* Feather the illustration into the reading area. */
    for (int x=135; x<260; ++x) for (int y=0; y<187; ++y) {
        uint8_t *v = p+(y*480+x)*3;
        unsigned rgb = (unsigned)v[0]*65536u+(unsigned)v[1]*256u+v[2];
        int f = x-135;
        rect(p,x,y,1,1,shade(t->ink,rgb,f*f/60));
    }
}

static void arrow(uint8_t *p, int x, int y, int side, unsigned color)
{
    for (int i = -4; i <= 4; ++i)
        rect(p,x-(i < 0 ? -i : i)*side,y+i,2,1,color);
}

static void title(uint8_t *p, const char *name, unsigned accent)
{
    spark(p,33,30,12,accent);
    spark(p,43,20,4,WHITE);
    label(p,56,20,3,WHITE,name);
}

static void choices(uint8_t *p, const char *const *labels, unsigned index, int editing,
                    unsigned accent)
{
    for (int i=0;i<3;++i) {
        int y = 63 + i*47;
        int active = (unsigned)i == index;
        if (active) {
            rect(p,22,y,2,27,WHITE);
            if (!editing) {
                rect(p,26,y,5,27,accent);
                arrow(p,186,y+13,1,WHITE);
            }
        }
        label(p,43,y+7,2,active ? WHITE : 0xBFC5D1u,labels[i]);
    }
}

int nero_draw_menu(uint8_t *p, const NeroMenu *menu, unsigned index, uint32_t tick)
{
    if (!p || !menu || index >= 3 || (unsigned)menu->palette > NERO_ALPINE ||
        !fits(menu->title,11)) return 0;
    for (int i=0;i<3;++i)
        if (!fits(menu->items[i],11) || !fits(menu->hints[i],30)) return 0;
    const Paint *t = paints+menu->palette;
    horizon(p,menu->palette,menu->still ? 0 : tick%480u);
    title(p,menu->title,t->accent);
    choices(p,menu->items,index,0,t->accent);
    label(p,22,205,2,WHITE,menu->hints[index]);
    rect(p,22,232,436,1,0x465165);
    label(p,22,244,1,MUTED,"UP / DOWN   SELECT");
    label(p,284,244,1,MUTED,"CROSS   OPEN    CIRCLE   BACK");
    return 1;
}

static void metrics(const Nero *a, uint8_t *p)
{
    char line[80];
    rect(p,22,234,436,1,0x425064);
    snprintf(line,sizeof line,"FPS %-4lu   BEAT %-10lu    FRAME %lu",
             (unsigned long)a->fps,(unsigned long)a->heartbeat,(unsigned long)a->frame_id);
    label(p,22,246,1,MUTED,line);
    label(p,401,246,1,WHITE,"NERO / 01");
}

static void menu(const Nero *a, uint8_t *p)
{
    unsigned bg = a->background;
    int editing = a->scene == NERO_SETTINGS;
    horizon(p,bg ? NERO_TIDE : NERO_SUNSET,a->reduce_motion ? 0 : a->phase);
    title(p,"Star Trail",RED);
    if (!a->reduce_motion) {
        int x = ((int)a->phase + 31) % 496 - 16;
        rect(p,x,59,14,2,bg ? 0x31525Au : 0x30343Fu);
    }
    choices(p,rows,a->selected,editing,RED);
    if (a->selected == 0) {
        label(p,242,176,1,editing ? HERO : MUTED,editing ? "EDITING / BACKGROUND" : "BACKGROUND");
        label(p,242,191,2,WHITE,bg ? "Lagoon" : "Charcoal");
        if (editing) {
            arrow(p,223,198,-1,HERO);
            arrow(p,350,198,1,HERO);
        }
        if (a->save_failed) label(p,242,212,1,0xFFAB8Au,"NOT SAVED / OLD COLOR RESTORED");
        if (editing) {
            label(p,22,199,1,WHITE,a->save_failed ? "CROSS   RETRY" : "LEFT / RIGHT   CHANGE");
            label(p,22,214,1,MUTED,"CIRCLE   BACK");
        } else label(p,22,205,1,WHITE,"CROSS   EDIT");
    } else if (a->selected == 1) {
        rect(p,240,85,232,73,paints[bg].ink);
        rect(p,240,85,3,73,RED);
        label(p,260,96,1,MUTED,"SESSION COUNT");
        number(p, 260, 116, 5, a->counter, WHITE);
        label(p,22,205,1,WHITE,"CROSS   ADD ONE");
        label(p,242,191,1,WHITE,"RESETS ON RESTART");
    } else {
        label(p,22,205,1,WHITE,"CROSS   CHOOSE MAP");
        label(p,242,176,1,STAR,"TWO ROUTES");
        label(p,242,191,2,WHITE,"Find three stars");
    }
    if (!editing) label(p,22,217,1,MUTED,"UP / DOWN   MOVE    TRIANGLE   MAPS");
    metrics(a,p);
}

static void game_menu(const Nero *a, uint8_t *p)
{
    rect(p,0,0,480,270,paints[a->background].ink);
    title(p,"Choose map",STAR);
    label(p,320,28,1,MUTED,"COLLECT ALL THREE STARS");
    for (int i=0;i<2;++i) {
        int x = 22+i*226, selected = (unsigned)i == a->layout;
        rect(p,x,65,210,128,selected ? WHITE : 0x465363);
        rect(p,x+2,67,206,124,i ? 0x202D40u : 0x302739u);
        for (int row=0;row<NERO_ROWS;++row) for (int col=0;col<NERO_COLS;++col) {
            int u = x+22+15*col, v = 83+15*row;
            char cell = maps[i][row][col];
            if (cell == '#') rect(p,u-6,v-6,13,13,0x7787A4u);
            else if (cell == '*') spark(p,u,v,6,STAR);
            else if (cell == 'P') disc(p,u,v,4,HERO);
            else rect(p,u,v,1,1,MUTED);
        }
        if (selected) {
            rect(p,x,193,210,3,RED);
            arrow(p,x+8,214,1,WHITE);
        }
        label(p,x+20,207,2,selected ? WHITE : MUTED,routes[i]);
    }
    label(p,22,244,1,WHITE,"LEFT / RIGHT   CHOOSE      CROSS   START      CIRCLE   BACK");
}

static void board(const Nero *a, uint8_t *p)
{
    int x, y;
    rect(p, 0, 0, 480, 270, INK);
    label(p, 48, 8, 2, WHITE, routes[a->layout]);
    for (int n=0; n<3; ++n) spark(p,276+16*n,15,6,(unsigned)n<a->stars ? STAR : WALL);
    text(p, 331, 10, 2, STAR, "STARS");
    number(p, 380, 10, 2, a->stars, STAR);
    text(p, 390, 10, 2, STAR, "/3");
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
                int r = a->reduce_motion ? 10 : 9 + (int)((a->phase/5u)%3u);
                disc(p,px+16,py+16,12,0x443A32u);
                spark(p,px+16,py+16,r,STAR);
                rect(p,px+14,py+14,5,5,STAR);
            }
            if (x == a->hero_x && y == a->hero_y) {
                disc(p, px+16, py+16, 12, HERO);
                rect(p, px+7, py+8, 19, 8, HERO);
                rect(p, px+9, py+10, 4, 4, INK);
                rect(p, px+20, py+10, 4, 4, INK);
                rect(p, px+11, py+22, 11, 2, 0x278E82u);
            }
        }
    }
    if (a->scene == NERO_PAUSE) {
        rect(p, 105, 99, 270, 74, INK);
        rect(p, 105, 99, 270, 3, RED);
        label(p, 187, 113, 3, WHITE, "Paused");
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
    text(p, 48, 257, 2, GAME_INK, footer);
}

void nero_render(Nero *a, uint8_t *rgb)
{
    ++a->frame_id;
    ++a->sample_frames;
    if (a->scene >= NERO_PLAY) board(a, rgb);
    else {
        if (a->scene == NERO_GAME_MENU) game_menu(a, rgb);
        else menu(a, rgb);
    }
}