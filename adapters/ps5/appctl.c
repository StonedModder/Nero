/*
 * Nero app-control payload.
 *
 * Reports the running big application and closes it only when the caller names
 * the exact title ID. One command per connection on TCP 9114, one answer line:
 *   status                    current big app, or none
 *   kill TITLE                stop only when the running title equals TITLE
 *
 * APIs come from libSceLncUtil/libSceSystemService via dlopen/dlsym so this
 * payload does not link SCE libraries. The request and its confirmation are
 * kept separate: the host must observe the app gone before claiming closure.
 */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#define NERO_PORT 9114
#define NERO_LOG "/data/nero-appctl.log"
#define NERO_LINE 256
#define NERO_NONE 0xffffffffu

typedef uint32_t (*get_running_fn)(void);
typedef int (*get_title_fn)(uint32_t, char *);
typedef int (*kill_app_fn)(uint32_t);
typedef int (*sys_kill_fn)(int, int, int, int);

static get_running_fn lnc_running;
static get_title_fn lnc_title;
static kill_app_fn lnc_kill;
static get_running_fn sys_running;
static get_title_fn sys_title;
static sys_kill_fn sys_kill;

static void log_line(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void log_line(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    putchar('\n');
    fflush(stdout);
    FILE *file = fopen(NERO_LOG, "a");
    if (file != NULL)
    {
        va_start(ap, fmt);
        vfprintf(file, fmt, ap);
        va_end(ap);
        fputc('\n', file);
        fclose(file);
    }
}

static void *open_module(const char *name)
{
    const char *dirs[] = {"/system/common/lib/", "/system/priv/lib/", ""};
    char path[128];
    for (size_t i = 0; i < sizeof(dirs) / sizeof(dirs[0]); i++)
    {
        snprintf(path, sizeof(path), "%s%s", dirs[i], name);
        void *handle = dlopen(path, RTLD_NOW | RTLD_GLOBAL);
        if (handle != NULL)
            return handle;
    }
    return NULL;
}

static void resolve(void)
{
    void *sys = open_module("libSceSystemService.sprx");
    void *lnc = open_module("libSceLncUtil.sprx");
    if (lnc == NULL)
        lnc = sys;
    if (lnc != NULL)
    {
        lnc_running = (get_running_fn)dlsym(lnc, "sceLncUtilGetAppIdOfRunningBigApp");
        lnc_title = (get_title_fn)dlsym(lnc, "sceLncUtilGetAppTitleId");
        lnc_kill = (kill_app_fn)dlsym(lnc, "sceLncUtilKillApp");
    }
    if (sys != NULL)
    {
        sys_running = (get_running_fn)dlsym(sys, "sceSystemServiceGetAppIdOfRunningBigApp");
        sys_title = (get_title_fn)dlsym(sys, "sceSystemServiceGetAppTitleId");
        sys_kill = (sys_kill_fn)dlsym(sys, "sceSystemServiceKillApp");
    }
}

static bool valid_title(const char *text)
{
    if (strlen(text) != 9)
        return false;
    for (int i = 0; i < 4; i++)
        if (text[i] < 'A' || text[i] > 'Z')
            return false;
    for (int i = 4; i < 9; i++)
        if (text[i] < '0' || text[i] > '9')
            return false;
    return true;
}

static uint32_t running_app(void)
{
    uint32_t app = NERO_NONE;
    if (lnc_running != NULL)
        app = lnc_running();
    if (app == NERO_NONE || app == 0)
    {
        if (sys_running != NULL)
        {
            int value = sys_running();
            if (value > 0)
                app = (uint32_t)value;
        }
    }
    return app;
}

static bool running_title(uint32_t app, char *title, size_t size)
{
    if (size < 16)
        return false;
    title[0] = '\0';
    if (lnc_title != NULL && lnc_title(app, title) == 0 && valid_title(title))
        return true;
    title[0] = '\0';
    if (sys_title != NULL && sys_title(app, title) == 0 && valid_title(title))
        return true;
    title[0] = '\0';
    return false;
}

static void status(char *answer, size_t size)
{
    uint32_t app = running_app();
    if (app == NERO_NONE || app == 0)
    {
        snprintf(answer, size, "OK none");
        return;
    }
    char title[32] = {0};
    if (running_title(app, title, sizeof(title)))
        snprintf(answer, size, "OK app_id=0x%08x title=%s", app, title);
    else
        snprintf(answer, size, "OK app_id=0x%08x title=unknown", app);
}

static void kill_title(const char *wanted, char *answer, size_t size)
{
    if (!valid_title(wanted))
    {
        snprintf(answer, size, "ERR invalid_title");
        return;
    }
    uint32_t app = running_app();
    if (app == NERO_NONE || app == 0)
    {
        snprintf(answer, size, "ERR no_app");
        return;
    }
    char title[32] = {0};
    if (!running_title(app, title, sizeof(title)))
    {
        snprintf(answer, size, "ERR title_unknown app_id=0x%08x", app);
        return;
    }
    if (strcmp(title, wanted) != 0)
    {
        snprintf(answer, size, "ERR title_mismatch expected=%s actual=%s", wanted, title);
        return;
    }
    int rc = -1;
    const char *source = "none";
    if (lnc_kill != NULL)
    {
        rc = lnc_kill(app);
        source = "lncutl";
        if (rc == 0)
            goto done;
    }
    if (sys_kill != NULL)
    {
        rc = sys_kill((int)app, -1, 0, 0);
        source = "systemservice";
        goto done;
    }
done:
    if (rc == 0)
        log_line("nero-appctl: kill %s app=0x%08x via %s accepted", title, app, source);
    else
        log_line("nero-appctl: kill %s app=0x%08x via %s rc=0x%08x", title, app, source, (uint32_t)rc);
    if (rc == 0)
        snprintf(answer, size, "OK requested app_id=0x%08x title=%s source=%s", app, title, source);
    else
        snprintf(answer, size, "ERR kill_failed app_id=0x%08x title=%s source=%s rc=0x%08x",
                 app, title, source, (uint32_t)rc);
}

static void handle(int client, char *answer, size_t size)
{
    char line[NERO_LINE];
    size_t used = 0;
    while (used + 1 < sizeof(line))
    {
        ssize_t got = recv(client, line + used, sizeof(line) - 1 - used, 0);
        if (got <= 0)
            break;
        used += (size_t)got;
        if (memchr(line, '\n', used) != NULL)
            break;
    }
    line[used] = '\0';
    char *end = strpbrk(line, "\r\n");
    if (end != NULL)
        *end = '\0';
    if (line[0] == '\0')
    {
        snprintf(answer, size, "ERR empty");
        return;
    }
    if (strcmp(line, "status") == 0)
    {
        status(answer, size);
    }
    else if (strncmp(line, "kill ", 5) == 0)
    {
        char wanted[32];
        snprintf(wanted, sizeof(wanted), "%s", line + 5);
        kill_title(wanted, answer, size);
    }
    else
    {
        snprintf(answer, size, "ERR unknown_command");
    }
}

int main(void)
{
    signal(SIGPIPE, SIG_IGN);
    resolve();
    log_line("nero-appctl: listening on %d lnc=%d sys=%d", NERO_PORT,
             lnc_kill != NULL, sys_kill != NULL);
    int server = socket(AF_INET, SOCK_STREAM, 0);
    if (server < 0)
        return 1;
    int one = 1;
    setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port = htons(NERO_PORT);
    if (bind(server, (struct sockaddr *)&addr, sizeof(addr)) < 0 || listen(server, 8) < 0)
    {
        log_line("nero-appctl: bind/listen failed: %s", strerror(errno));
        close(server);
        return 1;
    }
    for (;;)
    {
        int client = accept(server, NULL, NULL);
        if (client < 0)
            continue;
        struct timeval timeout = {.tv_sec = 2, .tv_usec = 0};
        setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
        char answer[NERO_LINE];
        handle(client, answer, sizeof(answer));
        (void)send(client, answer, strlen(answer), 0);
        (void)send(client, "\n", 1, 0);
        close(client);
    }
}
