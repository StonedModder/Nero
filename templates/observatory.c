/* An offline field guide: render a selected subject or open its field note.
 * Example: ./observatory sky down cross > orion.ppm  (Ubuntu) */
#include "../native/nero.h"
#include <stdio.h>
#include <string.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif

typedef struct {
    const char *key;
    NeroMenu menu;
    const char *notes[3];
} Guide;

static const Guide guides[] = {
    {"sky", {"Sky Atlas", {"Polaris", "Orion", "Pleiades"},
        {"Open the north star", "Find the belt", "Explore the cluster"}, NERO_SUNSET, 1},
        {"Near the north celestial pole", "Three bright stars in a row", "A star cluster in Taurus"}},
    {"tide", {"Tide Log", {"Spring tide", "Neap tide", "Slack water"},
        {"Open the lunar guide", "Read the tide range", "Check current direction"}, NERO_TIDE, 1},
        {"Near a new or full moon", "Smaller tidal range", "The current changes direction"}},
    {"summit", {"Summit", {"Saddle", "Cirque", "Arete"},
        {"Read the ridge", "Look for a hollow", "Trace the crest"}, NERO_ALPINE, 1},
        {"A low pass between peaks", "A bowl carved by a glacier", "A narrow glacial ridge"}}
};

static uint8_t pixels[NERO_BYTES];

int main(int argc, char **argv)
{
    if (argc < 2) {
        fputs("Usage: observatory sky|tide|summit [up|down|cross|circle ...] > page.ppm\n", stderr);
        return 2;
    }
    const Guide *guide = NULL;
    for (size_t i = 0; i < sizeof guides / sizeof guides[0]; ++i)
        if (!strcmp(guides[i].key, argv[1])) guide = &guides[i];
    if (!guide) return 2;
    NeroMenu page = guide->menu;
    unsigned index = 0;
    int open = 0;
    for (int i = 2; i < argc; ++i) {
        if (!nero_navigate(&index, argv[i], NULL)) return 2;
        open = !strcmp(argv[i], "cross");
    }
    if (open) page.hints[index] = guide->notes[index];
    if (!nero_draw_menu(pixels, &page, index, 0)) return 1;
#ifdef _WIN32
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) return 1;
#endif
    if (printf("P6\n%d %d\n255\n", NERO_WIDTH, NERO_HEIGHT) < 0 ||
        fwrite(pixels, 1, sizeof pixels, stdout) != sizeof pixels || fflush(stdout)) return 1;
    return 0;
}
