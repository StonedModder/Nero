#include <string.h>
#include "menu.h"

int move(int focus, const char *button) {
    if (!strcmp(button, "down")) return (focus + 1) % 3;
    if (!strcmp(button, "up")) return focus == 0 ? 2 : focus - 1;
    return focus;
}
