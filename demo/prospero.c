/* Nero's SDL2 frontend. Local pad by default; optional launch-owned pipes.
 * Build with the PS5 SDL2 development package, not the desktop compiler. */
#if defined(__linux__) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif
#define SDL_MAIN_HANDLED 1
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <poll.h>
#include <sys/stat.h>
#include <unistd.h>
#include <SDL.h>
#include <stdint.h>
#include <sys/time.h>
#include <string.h>
#include <stdio.h>
#include "../native/nero.h"

#ifndef NERO_BUILD
#error Supply a hexadecimal NERO_BUILD string for evidence correlation
#endif

static uint8_t pixels[NERO_BYTES];
static Nero app;
static Uint32 start;

typedef struct {
    SDL_GameController *pad;
    SDL_JoystickID id;
    int focused, running;
} Session;

#ifdef NERO_NET
#define NERO_NET_LOG 48
static struct { uint32_t ms; char event[24]; } net_events[NERO_NET_LOG];
static unsigned net_event_at, net_event_count;
static FILE *net_log_file;

/* Bounded event history for the app-owned channel and local diagnostics. */
static void net_note(uint32_t ms, const char *event)
{
    unsigned slot = net_event_at % NERO_NET_LOG;
    net_events[slot].ms = ms;
    snprintf(net_events[slot].event, sizeof net_events[slot].event, "%s", event);
    net_event_at++;
    if (net_event_count < NERO_NET_LOG) net_event_count++;
    if (net_log_file) {
        fprintf(net_log_file, "%u %s\n", (unsigned)ms, event);
        fflush(net_log_file);
    }
}
#endif

static void event_log(const char *event)
{
    fprintf(stderr, "{\"build\":\"%s\",\"ms\":%u,\"event\":\"%s\",\"scene\":\"%s\","
            "\"frame\":%u,\"beat\":%u,\"fps\":%u,\"background\":%u,\"counter\":%u,\"stars\":%u}\n",
            NERO_BUILD, (unsigned)(SDL_GetTicks()-start), event, nero_scene(&app),
            (unsigned)app.frame_id, (unsigned)app.heartbeat, (unsigned)app.fps,
            app.background, (unsigned)app.counter, app.stars);
#ifdef NERO_NET
    net_note((unsigned)(SDL_GetTicks()-start), event);
#endif
}

#ifndef NERO_FRAME_SOURCE
#define NERO_FRAME_SOURCE "app"
#endif

/* Only the current app's logical RGB surface, never the system display.
 * Publish one complete sample after the first present or an input edge.
 * No continuous recording, background writes or arbitrary output paths. */
static char destination[1024], temporary[1024];
static int snapshot_due, snapshot_enabled;
static unsigned long long capture_session;

/* Live pictures travel over inherited pipes. They need a session tag,
 * not a writable folder. This tag is for freshness, not authentication. */
static int begin_capture(void)
{
    capture_session = (unsigned long long)SDL_GetPerformanceCounter();
    return capture_session != 0;
}

static int snapshot_open(const char *prefs)
{
    snapshot_due = snapshot_enabled = 0;
    if (!prefs || !*prefs) return 0;
    size_t n = strlen(prefs);
    if (n > sizeof temporary - sizeof "Nero.frame.tmp" ||
        (prefs[n-1] != '/' && prefs[n-1] != '\\')) return 0;
    memcpy(destination, prefs, n);
    memcpy(temporary, prefs, n);
    memcpy(destination+n, "Nero.frame", sizeof "Nero.frame");
    memcpy(temporary+n, "Nero.frame.tmp", sizeof "Nero.frame.tmp");
    if (!begin_capture()) return 0;
    snapshot_due = snapshot_enabled = 1;
    return 1;
}

/* Signed offset from the local clock to the host UTC clock, set only by an
 * authenticated console handshake. Zero for local runs and the PC demo. */
static long long clock_offset_ms;

static int header(char *buffer)
{
    struct timeval tv;
    if (gettimeofday(&tv, NULL) || tv.tv_sec <= 0) {
        event_log("capture_clock_error");
        return -1;
    }
    long long local = (long long)tv.tv_sec * 1000 + tv.tv_usec / 1000;
    long long aligned = local + clock_offset_ms;
    const unsigned long long ms = aligned > 0 ? (unsigned long long)aligned : 0;
    return snprintf(buffer, 512,
        "{\"version\":1,\"source\":\"%s\",\"build\":\"%s\",\"session\":\"%016llx\","
        "\"captured_ms\":%llu,\"frame_id\":%u,\"width\":%d,\"height\":%d,\"format\":\"RGB24\","
        "\"beat\":%u,\"scene\":\"%s\",\"background\":%u,\"counter\":%u,\"stars\":%u,\"fps\":%u}\n",
        NERO_FRAME_SOURCE, NERO_BUILD, capture_session, ms, (unsigned)app.frame_id,
        NERO_WIDTH, NERO_HEIGHT, (unsigned)app.heartbeat, nero_scene(&app),
        app.background, (unsigned)app.counter, app.stars, (unsigned)app.fps);
}

static void snapshot_write(void)
{
    char buffer[512];
    snapshot_due = 0;
    if (!snapshot_enabled) return;
    int n = header(buffer);
    if (n <= 0 || n >= 512) return;
    FILE *out = fopen(temporary, "wb");
    if (!out) { event_log("capture_open_error"); return; }
    int ok = fwrite(buffer, 1, (size_t)n, out) == (size_t)n &&
        fwrite(pixels, 1, sizeof pixels, out) == sizeof pixels;
    if (fclose(out) != 0 || !ok || rename(temporary, destination) != 0) {
        remove(temporary);
        event_log("capture_write_error");
    } else event_log("frame_saved");
}

/* An opt-in local transport, not proof of pairing. Only a trusted launcher
 * may bind these pipes. They never open a listener or accept a file path. */
static const char *guard_tap(const char *line, size_t length, const char *session,
                             uint32_t frame, uint32_t age_ms, int focused, int *available)
{
    static const char *const keys[] = {
        "cross", "circle", "triangle", "left", "right", "up", "down"
    };
    if (!available) return NULL;
    const int granted = *available;
    *available = 0;
    if (granted != 1 || focused != 1 || !frame || age_ms > 2000u ||
        !line || !session || length > 48 || strlen(session) != 16 ||
        strspn(session, "0123456789abcdef") != 16) return NULL;
    for (size_t i = 0; i < sizeof keys / sizeof keys[0]; ++i) {
        char expected[49];
        int n = snprintf(expected, sizeof expected, "TAP %s %u %s\n",
                         session, (unsigned)frame, keys[i]);
        if (n > 0 && length == (size_t)n && !memcmp(line, expected, length)) return keys[i];
    }
    return NULL;
}

static struct {
    int enabled, available, requested;
    Uint32 started, taken, frame, pressed, hold_ms;
    char session[17], line[52];
    size_t used, sent, total;
    unsigned char packet[NERO_BYTES + 512];
} channel;

static int open_channel(void)
{
    for (int fd = 0; fd <= 1; ++fd) {
        struct stat st;
        int flags = fcntl(fd, F_GETFL);
        if (flags < 0 || fstat(fd, &st) || !S_ISFIFO(st.st_mode) ||
            (flags & O_ACCMODE) != (fd ? O_WRONLY : O_RDONLY) ||
            fcntl(fd, F_SETFL, flags | O_NONBLOCK) < 0) return 0;
    }
    if (signal(SIGPIPE, SIG_IGN) == SIG_ERR) return 0;
    snprintf(channel.session, sizeof channel.session, "%016llx", capture_session);
    channel.enabled = 1;
    return 1;
}

static int pending_io(void)
{
    return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR;
}

/* PAD <session> <frame hex> <10 bytes in lowercase hex> LF.
 * No tokenization, variable lengths, second commands or numeric coercion. */
static int begin_gesture(Uint32 now)
{
    char prefix[32];
    unsigned char data[10] = {0};
    int n = snprintf(prefix, sizeof prefix, "PAD %s %08x ", channel.session, (unsigned)channel.frame);
    int granted = channel.available;
    channel.available = 0;
    if (!granted || !channel.frame || now - channel.taken > 2000u ||
        n != 30 || channel.used != 51 || channel.line[50] != '\n' ||
        memcmp(channel.line, prefix, 30)) return 0;
    for (int i = 0; i < 20; ++i) {
        unsigned char c = (unsigned char)channel.line[30+i];
        unsigned value;
        if (c >= '0' && c <= '9') value = c - '0';
        else if (c >= 'a' && c <= 'f') value = c - 'a' + 10u;
        else return 0;
        data[i/2] = (unsigned char)(data[i/2] * 16u + value);
    }
    NeroPad state = {
        (uint16_t)(data[0] * 256u + data[1]),
        data[2]-100, data[3]-100, data[4]-100, data[5]-100,
        data[6], data[7], (uint16_t)(data[8] * 256u + data[9])
    };
    if (!nero_pad_begin(&app, state)) return 0;
    channel.pressed = SDL_GetTicks();
    channel.hold_ms = state.hold_ms;
    channel.used = 0;
    return 1;
}

/* Limit work per turn. EOF, a bad request or a lost foreground ends this
 * private launch. Do not re-arm a previous command when focus returns. */
static int receive_command(void)
{
    Uint32 now = SDL_GetTicks();
    if (channel.available && now - channel.taken > 2000u) channel.available = 0;
    if (channel.used >= sizeof channel.line ||
        (channel.used && now - channel.started > 500u)) return 0;
    ssize_t count = read(0, channel.line + channel.used, sizeof channel.line - channel.used);
    if (channel.hold_ms) {
        /* Poll focus and EOF throughout. Do not delay presentation or accept
         * another input until a new frame has been delivered after release. */
        if (count >= 0 || !pending_io() || !app.pad.hold_ms) return 0;
        if (now - channel.pressed >= channel.hold_ms) {
            nero_release_all(&app);
            channel.hold_ms = 0;
            channel.requested = 1;
            event_log("pad_released");
        }
        return 1;
    }
    if (count < 0) return pending_io();
    if (!count || channel.total) return 0;
    if (!channel.used) channel.started = now;
    channel.used += (size_t)count;
    if (channel.used == sizeof channel.line) return 0;
    if (!memchr(channel.line, '\n', channel.used)) return 1;
    if (channel.used >= 4 && !memcmp(channel.line, "PAD ", 4)) return begin_gesture(now);
    if (channel.used == 5 && !memcmp(channel.line, "LOOK\n", 5)) {
        channel.available = 0;
    } else {
        const char *button = guard_tap(channel.line, channel.used, channel.session,
            channel.frame, now - channel.taken, 1, &channel.available);
        if (!button) return 0;
        nero_action(&app, button);
        nero_release_all(&app);
        event_log("tap_released");
    }
    channel.used = 0;
    channel.requested = 1;
    return 1;
}

static int send_picture(void)
{
    if (channel.requested) {
        int n = header((char *)channel.packet);
        if (n <= 0 || n >= 512) return 0;
        channel.taken = SDL_GetTicks();
        channel.frame = app.frame_id;
        memcpy(channel.packet + n, pixels, sizeof pixels);
        channel.total = (size_t)n + sizeof pixels;
        channel.requested = 0;
        channel.sent = 0;
    }
    if (!channel.total) return 1;
    if (SDL_GetTicks() - channel.taken > 1000u) return 0;
    /* Bounded drain, never stall the render loop awaiting a slow reader. */
    Uint32 begin = SDL_GetTicks();
    for (int i = 0; i < 128; ++i) {
        ssize_t n = write(1, channel.packet + channel.sent, channel.total - channel.sent);
        if (n < 0) {
            if (!pending_io()) return 0;
            /* Give a ready reader a chance to drain the pipe without paying
             * a whole display interval for every partial write. */
            if (SDL_GetTicks() - begin >= 3u) return 1;
            struct pollfd p = {1, POLLOUT, 0};
            int ready = poll(&p, 1, 1);
            if (ready < 0) return errno == EINTR;
            if (!ready) return 1;
            if (!(p.revents & POLLOUT)) return 0;
            continue;
        }
        if (!n) return 0;
        channel.sent += (size_t)n;
        if (channel.sent == channel.total) {
            channel.total = 0;
            channel.available = 1;
            break;
        }
    }
    return 1;
}

#ifdef NERO_NET
/* Application-owned console channel. One authenticated command per connection.
 * A deployment token gates every request; without it the listener stays closed.
 * The app exports only its own logical frame, accepts allowlisted buttons and
 * sticks with bounded holds, and releases input on any disconnect. */
#include <sys/socket.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <arpa/inet.h>

#ifndef NERO_NET_PORT
#define NERO_NET_PORT 9100
#endif
#ifndef NERO_TOKEN_PATH
#define NERO_TOKEN_PATH "/data/homebrew/Nero.StarTrail/nero.token"
#endif

static const char *const net_buttons[] = {
    "cross", "circle", "triangle", "left", "right", "up", "down"
};

static struct {
    int on, listen_fd, fd, stop_after, quit;
    char token[33];
    char path[1024];
    char line[128];
    size_t used, out_len, out_sent;
    Uint32 started, built, deadline, pressed, taken;
    uint32_t frame, hold_ms;
    int want;
} net = {0, -1, -1, 0, 0, "", "", "", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0};

static const char *net_token_dir(void)
{
    static char dir[1024];
    const char *slash = NULL;
    size_t n = strlen(NERO_TOKEN_PATH);
    for (size_t i = 0; i < n; ++i) if (NERO_TOKEN_PATH[i] == '/') slash = &NERO_TOKEN_PATH[i + 1];
    if (!slash || (size_t)(slash - NERO_TOKEN_PATH) >= sizeof dir) return NULL;
    memcpy(dir, NERO_TOKEN_PATH, (size_t)(slash - NERO_TOKEN_PATH));
    dir[slash - NERO_TOKEN_PATH] = 0;
    return dir;
}

static FILE *net_open_log(void)
{
    const char *dir = net_token_dir();
    if (!dir) return NULL;
    snprintf(net.path, sizeof net.path, "%sevents.log", dir);
    return fopen(net.path, "ab");
}

static int net_load_token(void)
{
    FILE *f = fopen(NERO_TOKEN_PATH, "rb");
    if (!f) return 0;
    char buf[66];
    size_t n = fread(buf, 1, sizeof buf, f);
    fclose(f);
    while (n && (buf[n-1] == '\n' || buf[n-1] == '\r')) --n;
    if (n != 32) return 0;
    for (size_t i = 0; i < n; ++i)
        if (!((buf[i] >= '0' && buf[i] <= '9') || (buf[i] >= 'a' && buf[i] <= 'f'))) return 0;
    memcpy(net.token, buf, n);
    net.token[n] = 0;
    return 1;
}

static void net_reset_connection(void)
{
    if (net.fd >= 0) close(net.fd);
    net.fd = -1;
    net.used = 0;
    net.out_len = net.out_sent = 0;
    net.want = 0;
    net.stop_after = 0;
    if (net.hold_ms) {
        nero_release_all(&app);
        net.hold_ms = 0;
        event_log("pad_released");
    }
}

static int net_open(void)
{
    if (!net_load_token()) { event_log("net_no_token"); return 0; }
    if (!net_log_file) net_log_file = net_open_log();
    int s = socket(AF_INET, SOCK_STREAM, 0);
    if (s < 0) { event_log("net_socket_error"); return 0; }
    int one = 1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = htonl(INADDR_ANY);
    a.sin_port = htons(NERO_NET_PORT);
    int flags = fcntl(s, F_GETFL);
    if (flags < 0 || bind(s, (struct sockaddr *)&a, sizeof a) != 0 || listen(s, 4) != 0 ||
        fcntl(s, F_SETFL, flags | O_NONBLOCK) < 0) {
        close(s);
        event_log("net_bind_error");
        return 0;
    }
    snprintf(channel.session, sizeof channel.session, "%016llx", capture_session);
    net.listen_fd = s;
    net.on = 1;
    event_log("net_ready");
    return 1;
}

static void net_reply(const char *text)
{
    net.out_len = strlen(text);
    if (net.out_len > NERO_BYTES + 512) { net.out_len = 0; net_reset_connection(); return; }
    memcpy(channel.packet, text, net.out_len);
    net.out_sent = 0;
    net.deadline = SDL_GetTicks();
}

static int net_token_ok(const char *given, size_t length)
{
    size_t n = strlen(net.token);
    unsigned char diff = 0;
    if (!n || length != n) return 0;
    for (size_t i = 0; i < n; ++i) diff |= (unsigned char)(given[i] ^ net.token[i]);
    return diff == 0;
}

static void net_info(Uint32 now)
{
    char body[900];
    snprintf(body, sizeof body,
        "{\"ok\":true,\"version\":1,\"build\":\"%s\",\"session\":\"%s\",\"scene\":\"%s\","
        "\"frame\":%u,\"beat\":%u,\"fps\":%u,\"counter\":%u,\"background\":%u,\"stars\":%u,"
        "\"input\":%d,\"save_failed\":%d,\"settings\":\"%s\",\"port\":%u,\"uptime_ms\":%u}\n",
        NERO_BUILD, channel.session, nero_scene(&app), (unsigned)app.frame_id,
        (unsigned)app.heartbeat, (unsigned)app.fps, (unsigned)app.counter, app.background,
        app.stars, app.input_active, app.save_failed, app.settings[0] ? "configured" : "unset", (unsigned)NERO_NET_PORT, (unsigned)now);
    net_reply(body);
}

static void net_logs(const char *args)
{
    char body[700] = "{\"ok\":true,\"events\":[";
    unsigned cursor = 0, total = net_event_at;
    size_t size = strlen(body);
    if (sscanf(args, "%u", &cursor) != 1 || cursor > total) {
        net_reply("{\"ok\":false,\"error\":\"invalid\"}\n");
        return;
    }
    if (cursor < total - net_event_count) cursor = total - net_event_count;
    unsigned first = cursor;
    while (cursor < total) {
        unsigned slot = cursor % NERO_NET_LOG;
        /* Reserve the closing array, cursor, newline and NUL. Never advance
         * past an event that did not fit into this page. */
        int n = snprintf(body + size, sizeof body - size, "%s\"%s@%u\"",
                         cursor == first ? "" : ",", net_events[slot].event,
                         (unsigned)net_events[slot].ms);
        if (n < 0 || (size_t)n + 32 > sizeof body - size) break;
        size += (size_t)n;
        ++cursor;
    }
    snprintf(body + size, sizeof body - size, "],\"cursor\":%u}\n", cursor);
    net_reply(body);
}

static void net_tap(const char *args, Uint32 now)
{
    char session[20], key[16];
    unsigned frame = 0;
    if (sscanf(args, "%16s %u %15s", session, &frame, key) != 3 ||
        strlen(session) != 16 || strcmp(session, channel.session) ||
        !net.frame || frame != net.frame || now - net.taken > 2000u) {
        net_reply("{\"ok\":false,\"error\":\"stale_frame\"}\n");
        return;
    }
    for (size_t i = 0; i < sizeof net_buttons / sizeof net_buttons[0]; ++i) {
        if (!strcmp(key, net_buttons[i])) {
            net.frame = 0;
            nero_action(&app, key);
            nero_release_all(&app);
            event_log("tap_released");
            net.want = 1;
            return;
        }
    }
    net_reply("{\"ok\":false,\"error\":\"unsupported\"}\n");
}

/* PAD <session> <08x frame> <20 lowercase hex>: same gesture record as the
 * private pipe channel. The hold is timed here; a disconnect releases it. */
static void net_pad(const char *args, Uint32 now)
{
    char session[20], hex[24];
    unsigned frame = 0;
    unsigned char data[10] = {0};
    if (sscanf(args, "%16s %x %23s", session, &frame, hex) != 3 ||
        strlen(session) != 16 || strcmp(session, channel.session) ||
        !net.frame || frame != net.frame || now - net.taken > 2000u) {
        net_reply("{\"ok\":false,\"error\":\"stale_frame\"}\n");
        return;
    }
    size_t n = strlen(hex);
    for (size_t i = 0; i < n && i < 20; ++i) {
        unsigned char c = (unsigned char)hex[i];
        unsigned v;
        if (c >= '0' && c <= '9') v = c - '0';
        else if (c >= 'a' && c <= 'f') v = c - 'a' + 10u;
        else { net_reply("{\"ok\":false,\"error\":\"invalid\"}\n"); return; }
        data[i/2] = (unsigned char)(data[i/2] * 16u + v);
    }
    if (n != 20 || app.pad.hold_ms) { net_reply("{\"ok\":false,\"error\":\"invalid\"}\n"); return; }
    NeroPad state = {
        (uint16_t)(data[0] * 256u + data[1]),
        data[2]-100, data[3]-100, data[4]-100, data[5]-100,
        data[6], data[7], (uint16_t)(data[8] * 256u + data[9])
    };
    if (!nero_pad_begin(&app, state)) { net_reply("{\"ok\":false,\"error\":\"invalid\"}\n"); return; }
    net.frame = 0;
    net.pressed = now;
    net.hold_ms = state.hold_ms;
}

static void net_command(Uint32 now)
{
    char *text = net.line;
    size_t length = net.used;
    if (length && text[length - 1] != '\n') { net_reset_connection(); return; }
    if (length) text[length - 1] = 0;
    /* HELLO <token> <host UTC ms> <command...>. The authenticated caller
     * supplies the UTC time base; frame timestamps use that same clock. */
    if (strncmp(text, "HELLO ", 6) || !net_token_ok(text + 6, 32) || text[38] != ' ' ||
        !text[39]) {
        net_reply("{\"ok\":false,\"error\":\"unpaired\"}\n");
        return;
    }
    const char *p = text + 39;
    size_t digits = 0;
    long long host_ms = 0;
    while (digits < 16 && p[digits] >= '0' && p[digits] <= '9') {
        host_ms = host_ms * 10 + (p[digits] - '0');
        ++digits;
    }
    struct timeval tv;
    if (digits < 12 || p[digits] != ' ' || !p[digits + 1] || gettimeofday(&tv, NULL) ||
        tv.tv_sec <= 0) {
        net_reply("{\"ok\":false,\"error\":\"invalid\"}\n");
        return;
    }
    long long local = (long long)tv.tv_sec * 1000 + tv.tv_usec / 1000;
    if (host_ms > 1) clock_offset_ms = host_ms - local;
    const char *args = p + digits + 1;
    if (!strcmp(args, "INFO")) { net_info(now); return; }
    if (!strcmp(args, "LOOK")) { net.want = 1; return; }
    if (!strcmp(args, "RELEASE")) {
        nero_release_all(&app);
        net.hold_ms = 0;
        net_reply("{\"ok\":true,\"released\":true}\n");
        return;
    }
    if (!strcmp(args, "QUIT")) {
        nero_release_all(&app);
        net.hold_ms = 0;
        net.stop_after = 1;
        net_reply("{\"ok\":true,\"stopping\":true}\n");
        return;
    }
    if (!strncmp(args, "LOG ", 4)) { net_logs(args + 4); return; }
    if (!strncmp(args, "TAP ", 4)) { net_tap(args + 4, now); return; }
    if (!strncmp(args, "PAD ", 4)) { net_pad(args + 4, now); return; }
    net_reply("{\"ok\":false,\"error\":\"unsupported\"}\n");
}

static void net_flush(Uint32 now)
{
    while (net.out_sent < net.out_len) {
        ssize_t n = write(net.fd, channel.packet + net.out_sent, net.out_len - net.out_sent);
        if (n > 0) { net.out_sent += (size_t)n; continue; }
        if (n < 0 && pending_io()) {
            if (now - net.deadline > 1000u) net_reset_connection();
            return;
        }
        net_reset_connection();
        return;
    }
    int stop = net.stop_after;
    net_reset_connection();
    if (stop) net.quit = 1;
}

static void net_service(Uint32 now)
{
    if (net.fd < 0) {
        int c = accept(net.listen_fd, NULL, NULL);
        if (c < 0) return;
        int one = 1, flags = fcntl(c, F_GETFL);
        setsockopt(c, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        if (flags < 0 || fcntl(c, F_SETFL, flags | O_NONBLOCK) < 0) { close(c); return; }
        net.fd = c;
        net.used = 0;
        net.started = now;
        net.built = 0;
        return;
    }
    if (net.hold_ms) {
        /* One command per nonblocking connection. EOF, an extra byte or a
         * permanent read error cancels the gesture before the next frame. */
        unsigned char byte;
        ssize_t peer = recv(net.fd, &byte, 1, MSG_PEEK);
        if (peer >= 0 || !pending_io()) { net_reset_connection(); return; }
        if (now - net.pressed >= net.hold_ms) {
            nero_release_all(&app);
            net.hold_ms = 0;
            event_log("pad_released");
            net.want = 1;
        }
        return;
    }
    if (net.out_len) { net_flush(now); return; }
    if (net.want) return;
    if (net.used >= sizeof net.line) { net_reset_connection(); return; }
    if (now - net.started > 2000u) { net_reset_connection(); return; }
    if (net.built && now - net.built > 2000u) { net_reset_connection(); return; }
    ssize_t n = read(net.fd, net.line + net.used, sizeof net.line - net.used);
    if (n > 0) {
        net.used += (size_t)n;
        char *newline = memchr(net.line, '\n', net.used);
        if (!newline) {
            if (net.used == sizeof net.line) net_reset_connection();
            return;
        }
        if ((size_t)(newline - net.line) + 1 != net.used) { net_reset_connection(); return; }
        net.built = now;
        net_command(now);
    } else if (n == 0) {
        net_reset_connection();
    } else if (!pending_io()) {
        net_reset_connection();
    }
}

/* Called after each present: a fresh logical frame is copied out once. */
static void net_after_render(Uint32 now)
{
    if (!net.want || net.out_len || net.fd < 0) return;
    int n = header((char *)channel.packet);
    if (n <= 0 || n >= 512) { net_reset_connection(); return; }
    net.taken = now;
    net.frame = app.frame_id;
    net.built = now;
    memcpy(channel.packet + n, pixels, sizeof pixels);
    net.out_len = (size_t)n + sizeof pixels;
    net.out_sent = 0;
    net.deadline = now;
    net.want = 0;
    net_flush(now);
}

static void net_close(void)
{
    net_reset_connection();
    if (net.listen_fd >= 0) close(net.listen_fd);
    net.listen_fd = -1;
    net.on = 0;
    if (net_log_file) { fclose(net_log_file); net_log_file = NULL; }
}
#endif /* NERO_NET */

static void suspend_input(void)
{
    snapshot_due = 0;
    if (app.scene == NERO_PLAY) nero_action(&app, "circle");
    nero_release_all(&app);
}

static void detach(Session *s)
{
    suspend_input();
    snapshot_due = s->focused && s->running && snapshot_enabled;
    if (s->pad) SDL_GameControllerClose(s->pad);
    s->id = -1;
    s->pad = NULL;
}

static void attach(Session *s, int index)
{
    if (s->pad || index < 0 || !SDL_IsGameController(index)) return;
    s->pad = SDL_GameControllerOpen(index);
    if (!s->pad) return;
    s->id = SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(s->pad));
    if (s->id < 0) detach(s);
    else event_log("controller_ready");
}

static void route(Session *s, const SDL_Event *e)
{
    static const char *const keys[SDL_CONTROLLER_BUTTON_MAX] = {
        [SDL_CONTROLLER_BUTTON_A] = "cross", [SDL_CONTROLLER_BUTTON_B] = "circle",
        [SDL_CONTROLLER_BUTTON_Y] = "triangle", [SDL_CONTROLLER_BUTTON_DPAD_UP] = "up",
        [SDL_CONTROLLER_BUTTON_DPAD_DOWN] = "down", [SDL_CONTROLLER_BUTTON_DPAD_LEFT] = "left",
        [SDL_CONTROLLER_BUTTON_DPAD_RIGHT] = "right"
    };
    if (!s->running) return;
#ifdef NERO_NET
    /* Losing the foreground, or leaving, never leaves a held gesture behind. */
    if (net.on && (e->type == SDL_APP_WILLENTERBACKGROUND ||
        e->type == SDL_APP_DIDENTERBACKGROUND || e->type == SDL_QUIT ||
        e->type == SDL_APP_TERMINATING ||
        (e->type == SDL_WINDOWEVENT && (e->window.event == SDL_WINDOWEVENT_FOCUS_LOST ||
            e->window.event == SDL_WINDOWEVENT_HIDDEN || e->window.event == SDL_WINDOWEVENT_MINIMIZED)))) {
        nero_release_all(&app);
        net.hold_ms = 0;
    }
#endif
    if (channel.enabled && (e->type == SDL_APP_WILLENTERBACKGROUND ||
        e->type == SDL_APP_DIDENTERBACKGROUND ||
        (e->type == SDL_WINDOWEVENT && (e->window.event == SDL_WINDOWEVENT_FOCUS_LOST ||
            e->window.event == SDL_WINDOWEVENT_HIDDEN || e->window.event == SDL_WINDOWEVENT_MINIMIZED)) ||
        e->type == SDL_CONTROLLERBUTTONDOWN || e->type == SDL_CONTROLLERDEVICEREMOVED)) {
        channel.available = 0;
        s->running = 0;
        nero_release_all(&app);
        return;
    }
    switch (e->type) {
    case SDL_QUIT: case SDL_APP_TERMINATING:
        s->running = 0;
        nero_release_all(&app);
        break;
    case SDL_APP_WILLENTERBACKGROUND:
        s->focused = 0; suspend_input(); break;
    case SDL_APP_DIDENTERFOREGROUND:
        s->focused = 1; snapshot_due = snapshot_enabled; break;
    case SDL_WINDOWEVENT:
        if (e->window.event == SDL_WINDOWEVENT_FOCUS_LOST) {
            s->focused = 0; suspend_input();
        } else if (e->window.event == SDL_WINDOWEVENT_FOCUS_GAINED) {
            s->focused = 1; snapshot_due = snapshot_enabled;
        }
        break;
    case SDL_CONTROLLERDEVICEADDED: attach(s, e->cdevice.which); break;
    case SDL_CONTROLLERDEVICEREMOVED:
        if (s->id == e->cdevice.which) { detach(s); event_log("controller_lost"); }
        break;
    case SDL_CONTROLLERBUTTONUP: case SDL_CONTROLLERBUTTONDOWN: {
        const unsigned button = e->cbutton.button;
        if (!s->focused || s->id < 0 || s->id != e->cbutton.which) break;
        if (e->type == SDL_CONTROLLERBUTTONUP) { nero_release_all(&app); break; }
        if (button == SDL_CONTROLLER_BUTTON_START && app.scene == NERO_PAUSE) {
            s->running = 0; nero_release_all(&app); break;
        }
        if (button == SDL_CONTROLLER_BUTTON_X) snapshot_due = snapshot_enabled;
        else if (button < SDL_CONTROLLER_BUTTON_MAX && keys[button]) {
            nero_action(&app, keys[button]);
            snapshot_due = snapshot_enabled;
        }
        break;
    }
    default: break;
    }
}

#ifdef NERO_G19
#define GL_GLEXT_PROTOTYPES 1
#include <GL/glcorearb.h>

enum { DISPLAY_W = 1920, DISPLAY_H = 1080 };
typedef struct {
    SDL_GLContext context;
    GLuint texture, reader;
} DisplayGL;

/* The target SDL video driver owns the EGL surface and context. Keep all
 * operations, including teardown, on the same thread as SDL_Init. */
static SDL_Window *display_window(void)
{
    SDL_GL_ResetAttributes();
    if (SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_CORE) ||
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3) ||
        SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 3) ||
        SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1) ||
        SDL_GL_SetAttribute(SDL_GL_RED_SIZE, 8) || SDL_GL_SetAttribute(SDL_GL_GREEN_SIZE, 8) ||
        SDL_GL_SetAttribute(SDL_GL_BLUE_SIZE, 8) || SDL_GL_SetAttribute(SDL_GL_ALPHA_SIZE, 8))
        return NULL;
    return SDL_CreateWindow("Nero", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                            DISPLAY_W, DISPLAY_H, SDL_WINDOW_SHOWN | SDL_WINDOW_OPENGL);
}

static int display_open(DisplayGL *d, SDL_Window *window)
{
    int w = 0, h = 0;
    d->context = SDL_GL_CreateContext(window);
    if (!d->context || SDL_GL_MakeCurrent(window, d->context)) return 0;
    SDL_GL_GetDrawableSize(window, &w, &h);
    if (w != DISPLAY_W || h != DISPLAY_H) return 0;
    if (SDL_GL_SetSwapInterval(1) != 0) event_log("using_frame_timer");
    glViewport(0, 0, w, h);
    glDisable(GL_DITHER);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glGenTextures(1, &d->texture);
    glBindTexture(GL_TEXTURE_2D, d->texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, NERO_WIDTH, NERO_HEIGHT, 0,
                 GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glGenFramebuffers(1, &d->reader);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, d->reader);
    glFramebufferTexture2D(GL_READ_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, d->texture, 0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    return d->texture && d->reader &&
           glCheckFramebufferStatus(GL_READ_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE &&
           glGetError() == GL_NO_ERROR;
}

#ifdef NERO_DISPLAY_TAG
/* N1 | build (8 bytes) | frame (4 bytes) | CRC16-CCITT, all MSB first.
 * Readable through scaled HDMI. A diagnostic, not proof of identity. */
static int display_stamp(uint8_t *rgb, uint32_t frame)
{
    static const char build[] = NERO_BUILD;
    uint8_t data[16] = {'N', '1'};
    if (sizeof(build) != 17) return 0;
    for (unsigned i = 0; i < 16; ++i) {
        unsigned char c = (unsigned char)build[i];
        unsigned v;
        if ('0' <= c && c <= '9') v = c - '0';
        else if ('a' <= c && c <= 'f') v = c - 'a' + 10;
        else return 0;
        data[2 + i / 2] |= (uint8_t)(v << (i % 2 ? 0 : 4));
    }
    for (unsigned i = 0; i < 4; ++i) data[10 + i] = (uint8_t)(frame >> (24 - 8*i));
    uint16_t crc = 0xffffu;
    for (unsigned i = 0; i < 14; ++i) {
        crc ^= (uint16_t)data[i] << 8;
        for (unsigned j = 0; j < 8; ++j)
            crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0));
    }
    data[14] = (uint8_t)(crc >> 8);
    data[15] = (uint8_t)crc;
    for (unsigned bit = 0; bit < 128; ++bit) {
        unsigned x = 342 + 3 * (bit % 32), y = 255 + 3 * (bit / 32);
        int shade = (data[bit / 8] & (0x80u >> (bit % 8))) ? 232 : 24;
        for (unsigned row = y; row < y + 3; ++row)
            memset(rgb + 3 * (NERO_WIDTH * row + x), shade, 9);
    }
    return 1;
}
#endif

static int display_draw(const DisplayGL *d)
{
    /* Upload only the logical surface. Scale and flip the top-down image in
     * one nearest-neighbour blit; no full-size CPU buffer or readback. */
    nero_render(&app, pixels);
#ifdef NERO_DISPLAY_TAG
    if (!display_stamp(pixels, app.frame_id)) return 0;
#endif
    glBindTexture(GL_TEXTURE_2D, d->texture);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, NERO_WIDTH, NERO_HEIGHT, GL_RGB, GL_UNSIGNED_BYTE, pixels);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, d->reader);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    glBlitFramebuffer(0, 0, NERO_WIDTH, NERO_HEIGHT, 0, DISPLAY_H, DISPLAY_W, 0,
                      GL_COLOR_BUFFER_BIT, GL_NEAREST);
    return glGetError() == GL_NO_ERROR;
}

static int display_present(const DisplayGL *d, SDL_Window *window)
{
    if (!display_draw(d)) return 0;
    SDL_ClearError();
    SDL_GL_SwapWindow(window);
    if (*SDL_GetError() || glGetError() != GL_NO_ERROR) return 0;
    if (snapshot_due) snapshot_write();
    return 1;
}

static void display_close(DisplayGL *d)
{
    if (!d->context) return;
    if (d->reader) glDeleteFramebuffers(1, &d->reader);
    if (d->texture) glDeleteTextures(1, &d->texture);
    SDL_GL_DeleteContext(d->context);
    *d = (DisplayGL){0};
}
#else
static int present(SDL_Renderer *renderer, SDL_Texture *frame)
{
    nero_render(&app, pixels);
    if (SDL_UpdateTexture(frame, NULL, pixels, NERO_WIDTH*3) != 0 ||
        SDL_RenderClear(renderer) != 0 || SDL_RenderCopy(renderer, frame, NULL, NULL) != 0) return 0;
    SDL_RenderPresent(renderer);
    if (snapshot_due) snapshot_write();
    return 1;
}

#endif

int main(int argc, char **argv)
{
    Session s = {NULL, -1, 1, 1};
    SDL_Window *window = NULL;
#ifdef NERO_G19
    DisplayGL display = {0};
#else
    SDL_Renderer *renderer = NULL;
    SDL_Texture *frame = NULL;
#endif
    char *prefs = NULL;
    Uint32 prev, last_log, last_scan;
    int result = 1;
    SDL_SetMainReady();
    if (SDL_Init(SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER | SDL_INIT_TIMER) != 0) goto end;
    start = SDL_GetTicks();
    prefs = SDL_GetPrefPath("Nero", "StarTrail");
#ifdef NERO_NET
    if (!prefs) {
        const char *dir = net_token_dir();
        if (dir) prefs = SDL_strdup(dir);
    }
#endif
    nero_init_at(&app, event_log, prefs);
    if (argc == 2 && !strcmp(argv[1], "--nero-private-pipe-v1")) {
        snapshot_enabled = snapshot_due = 0;
        if (!begin_capture() || !open_channel()) goto end;
    } else if (!snapshot_open(prefs)) {
        event_log("capture_unavailable");
    }
#ifdef NERO_NET
    /* The console build opens the app-owned channel only when a deployment
     * token is present in the private folder. Never a fallback path. */
    if (!channel.enabled && begin_capture()) net_open();
#endif
#ifdef NERO_G19
    window = display_window();
    if (!window || !display_open(&display, window)) goto end;
#else
    /* Offscreen PC tests have no desktop to switch into fullscreen. A failed
     * accelerated context here destroys focus before the first picture. */
    const int offscreen = !strcmp(NERO_FRAME_SOURCE, "host") &&
        SDL_GetCurrentVideoDriver() && !strcmp(SDL_GetCurrentVideoDriver(), "dummy");
    window = SDL_CreateWindow("Nero", SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED,
                              offscreen ? NERO_WIDTH : 1920, offscreen ? NERO_HEIGHT : 1080,
                              SDL_WINDOW_SHOWN | (offscreen ? 0 : SDL_WINDOW_FULLSCREEN_DESKTOP));
    if (!window) goto end;
    renderer = SDL_CreateRenderer(window, -1, offscreen ? SDL_RENDERER_SOFTWARE :
                                  SDL_RENDERER_ACCELERATED | SDL_RENDERER_PRESENTVSYNC);
    if (!renderer) renderer = SDL_CreateRenderer(window, -1, 0);
    if (!renderer || SDL_RenderSetLogicalSize(renderer, NERO_WIDTH, NERO_HEIGHT) != 0) goto end;
    frame = SDL_CreateTexture(renderer, SDL_PIXELFORMAT_RGB24, SDL_TEXTUREACCESS_STREAMING,
                              NERO_WIDTH, NERO_HEIGHT);
    if (!frame) goto end;
#endif
    prev = last_log = SDL_GetTicks(); last_scan = prev - 1000u;
    while (s.running) {
        SDL_Event e;
        Uint32 now = SDL_GetTicks();
        for (int n=0; n<128 && s.running && SDL_PollEvent(&e); ++n) route(&s, &e);
        if (!s.running) break;
        if (s.pad && !SDL_GameControllerGetAttached(s.pad)) {
            if (channel.enabled) break;
            detach(&s);
        }
        if (!s.pad && now-last_scan >= 1000u) {
            int count = SDL_NumJoysticks();
            for (int i=0; !s.pad && i<count; ++i) attach(&s, i);
            last_scan = now;
        }
        if (!s.focused) { prev = now; SDL_Delay(40); continue; }
        if (channel.enabled && !(SDL_GetWindowFlags(window) & SDL_WINDOW_INPUT_FOCUS)) break;
        if (channel.enabled && !receive_command()) { event_log("channel_closed"); break; }
#ifdef NERO_NET
        if (net.on) net_service(now);
#endif
        nero_tick(&app, now-prev); prev = now;
#ifdef NERO_G19
        if (!display_present(&display, window)) goto end;
#else
        if (!present(renderer, frame)) goto end;
#endif
        if (channel.enabled && !send_picture()) { event_log("channel_write_error"); break; }
#ifdef NERO_NET
        if (net.on) {
            net_after_render(SDL_GetTicks());
            if (net.quit) break;
        }
#endif
        if (app.frame_id == 1) event_log("first_present");
        if (now-last_log >= 1000u) { event_log("heartbeat"); last_log = now; }
        Uint32 used = SDL_GetTicks()-now;
        if (used < 16u) SDL_Delay(16u-used);
    }
    result = 0;
end:
    nero_release_all(&app);
    event_log(result ? "display_error" : "stopped");
#ifdef NERO_NET
    if (net.on) net_close();
#endif
    detach(&s);
#ifdef NERO_G19
    display_close(&display);
#else
    if (frame) SDL_DestroyTexture(frame);
    if (renderer) SDL_DestroyRenderer(renderer);
#endif
    if (window) SDL_DestroyWindow(window);
    SDL_free(prefs);
    SDL_Quit();
    return result;
}
