/* A software framebuffer. The only commands are frame and individual taps. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif
#include "menu.h"

static const char *items[] = {"Audio", "Music", "Voice"};
static const unsigned char glyphs[][5] = {
    {2,5,7,5,5}, {5,5,5,5,7}, {6,5,5,5,6}, {7,2,2,2,7}, {7,5,5,5,7},
    {5,7,7,5,5}, {7,4,7,1,7}, {7,4,4,4,7}, {5,5,5,5,2}, {7,4,6,4,7}
};
static const int label[][5] = {{0,1,2,3,4}, {5,1,6,3,7}, {8,4,3,7,9}};
static unsigned char pixels[108][192][3];
static unsigned char accent[3];

static void paint(int focus, int tick) {
    for (int y = 0; y < 108; ++y) for (int x = 0; x < 192; ++x) {
        int row = (y - 12) / 30, dy = (y - 12) % 30;
        int inside = y >= 12 && row < 3 && dy < 24 && x >= 16 && x < 176;
        int active = inside && row == focus;
        int col = (x - 76) / 8;
        int ink = inside && x >= 76 && col < 5 && dy >= 7 && dy < 17 &&
                  (glyphs[label[row][col]][(dy - 7) / 2] & (4 >> ((x - 76) % 8 / 2)));
        for (int c = 0; c < 3; ++c)
            pixels[y][x][c] = ink ? (active ? 12 : 246) : active ? accent[c] :
                inside ? 38 + c * 10 : 10 + c * 7 + ((x + tick) % 48 == 0 ? 18 : 0);
    }
}

int main(void) {
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    const char *build = getenv("NERO_BUILD"), *session = getenv("NERO_SESSION");
    FILE *f = fopen("accent.txt", "r");
    if (!build || !session || !f || fscanf(f, "%hhu %hhu %hhu", &accent[0], &accent[1], &accent[2]) != 3) return 1;
    fclose(f);
    char command[32];
    int focus = 0, pending = 0, delay = 0, tick = 0;
    while (fgets(command, sizeof command, stdin)) {
        command[strcspn(command, "\r\n")] = 0;
        if (strcmp(command, "frame")) {
            pending = move(focus, command);
            delay = 2;
        }
        if (delay && !--delay) focus = pending;
        paint(focus, ++tick);
        printf("{\"build\":\"%s\",\"session\":\"%s\",\"seq\":%d,\"width\":192,\"height\":108,"
               "\"focus\":\"%s\",\"color\":[%u,%u,%u],\"nodes\":[", build, session, tick,
               items[focus], accent[0], accent[1], accent[2]);
        for (int i = 0; i < 3; ++i)
            printf("%s{\"id\":\"%s\",\"box\":[16,%d,160,24],\"source\":\"menu.c\",\"line\":5}",
                   i ? "," : "", items[i], 12 + i * 30);
        printf("]}\n");
        if (fwrite(pixels, 1, sizeof pixels, stdout) != sizeof pixels || fflush(stdout)) return 1;
    }
    return 0;
}
