#define main nero_sdl_entry
#define SDL_MAIN_HANDLED 1
#include "../../demo/prospero.c"
#undef main

#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#ifdef NDEBUG
#error Guard contract tests require assertions enabled
#endif

#define GUARD_SESSION "0123456789abcdef"
#define GUARD_PREFIX "TAP " GUARD_SESSION " "
#define GUARD_VALID GUARD_PREFIX "42 cross\n"

static size_t guard_case_count;

static void guard_expect(const char *line, size_t length,
                         const char *session, uint32_t frame,
                         uint32_t age_ms, int focused,
                         int *available, const char *expected)
{
    const char *result = guard_tap(line, length, session, frame,
                                   age_ms, focused, available);

    assert(*available == 0);
    if (expected == NULL) {
        assert(result == NULL);
    } else {
        assert(result != NULL);
        assert(strcmp(result, expected) == 0);
    }
    ++guard_case_count;
}

static void guard_fresh(const char *line, size_t length,
                        const char *session, uint32_t frame,
                        uint32_t age_ms, int focused,
                        const char *expected)
{
    int available = 1;

    guard_expect(line, length, session, frame, age_ms, focused,
                 &available, expected);
}

#define GUARD_CASE(text, session, frame, age, focused, expected) \
    guard_fresh((text), sizeof(text) - 1u, (session), (frame), \
                (age), (focused), (expected))

#define GUARD_REJECT(text) \
    GUARD_CASE(text, GUARD_SESSION, 42u, 0u, 1, NULL)

static void guard_test_buttons(void)
{
    GUARD_CASE(GUARD_PREFIX "42 cross\n", GUARD_SESSION,
               42u, 0u, 1, "cross");
    GUARD_CASE(GUARD_PREFIX "42 circle\n", GUARD_SESSION,
               42u, 1u, 1, "circle");
    GUARD_CASE(GUARD_PREFIX "42 triangle\n", GUARD_SESSION,
               42u, 1999u, 1, "triangle");
    GUARD_CASE(GUARD_PREFIX "42 left\n", GUARD_SESSION,
               42u, 2000u, 1, "left");
    GUARD_CASE(GUARD_PREFIX "42 right\n", GUARD_SESSION,
               42u, 0u, 1, "right");
    GUARD_CASE(GUARD_PREFIX "42 up\n", GUARD_SESSION,
               42u, 0u, 1, "up");
    GUARD_CASE(GUARD_PREFIX "42 down\n", GUARD_SESSION,
               42u, 0u, 1, "down");

    GUARD_REJECT(GUARD_PREFIX "42 square\n");
    GUARD_REJECT(GUARD_PREFIX "42 CROSS\n");
    GUARD_REJECT(GUARD_PREFIX "42 Cross\n");
    GUARD_REJECT(GUARD_PREFIX "42 cros\n");
    GUARD_REJECT(GUARD_PREFIX "42 crosses\n");
    GUARD_REJECT(GUARD_PREFIX "42 upright\n");
    GUARD_REJECT(GUARD_PREFIX "42 left right\n");
    GUARD_REJECT(GUARD_PREFIX "42 \n");
}

static void guard_test_commands_and_spacing(void)
{
    GUARD_REJECT("");
    GUARD_REJECT("\n");
    GUARD_REJECT("TAP\n");
    GUARD_REJECT("tap " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("Tap " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("PRESS " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("HOLD " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("QUIT " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("STATUS\n");
    GUARD_REJECT("CAPTURE\n");
    GUARD_REJECT(" TAP " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("TAP  " GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("TAP\t" GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("TAP" GUARD_SESSION " 42 cross\n");
    GUARD_REJECT("TAP " GUARD_SESSION "  42 cross\n");
    GUARD_REJECT("TAP " GUARD_SESSION "\t42 cross\n");
    GUARD_REJECT(GUARD_PREFIX "42  cross\n");
    GUARD_REJECT(GUARD_PREFIX "42\tcross\n");
    GUARD_REJECT(GUARD_PREFIX "42\vcross\n");
    GUARD_REJECT(GUARD_PREFIX "42\fcross\n");
    GUARD_REJECT(GUARD_PREFIX "42\ncross\n");
    GUARD_REJECT(GUARD_PREFIX "42cross\n");
    GUARD_REJECT(GUARD_PREFIX "42 cross \n");
    GUARD_REJECT(GUARD_PREFIX "42 cross\r\n");
    GUARD_REJECT(GUARD_PREFIX "42 cross\r");
    GUARD_REJECT(GUARD_PREFIX "42 cross");
    GUARD_REJECT(GUARD_VALID "\n");
    GUARD_REJECT(GUARD_VALID " ");
    GUARD_REJECT(GUARD_VALID "extra");
    GUARD_REJECT(GUARD_VALID GUARD_VALID);
    GUARD_REJECT(GUARD_VALID "STATUS\n");
}

static void guard_test_sessions(void)
{
    GUARD_CASE("TAP 0000000000000000 42 cross\n",
               "0000000000000000", 42u, 0u, 1, "cross");
    GUARD_CASE("TAP ffffffffffffffff 42 cross\n",
               "ffffffffffffffff", 42u, 0u, 1, "cross");
    GUARD_REJECT("TAP 1123456789abcdef 42 cross\n");
    GUARD_REJECT("TAP 0123456789abcdee 42 cross\n");
    GUARD_CASE(GUARD_VALID, "fedcba9876543210", 42u, 0u, 1, NULL);
    GUARD_REJECT("TAP  42 cross\n");
    GUARD_REJECT("TAP 0123456789abcde 42 cross\n");
    GUARD_REJECT("TAP 0123456789abcdef0 42 cross\n");
    GUARD_REJECT("TAP 0123456789ABCDEF 42 cross\n");
    GUARD_REJECT("TAP 0123456789abcdeg 42 cross\n");
    GUARD_REJECT("TAP 0123456789abcde- 42 cross\n");
    GUARD_CASE("TAP 0123456789ABCDEF 42 cross\n",
               "0123456789ABCDEF", 42u, 0u, 1, NULL);
    GUARD_CASE("TAP 0123456789abcdeg 42 cross\n",
               "0123456789abcdeg", 42u, 0u, 1, NULL);
    GUARD_CASE("TAP 0123456789abcde 42 cross\n",
               "0123456789abcde", 42u, 0u, 1, NULL);
    GUARD_CASE("TAP 0123456789abcdef0 42 cross\n",
               "0123456789abcdef0", 42u, 0u, 1, NULL);
}

static void guard_test_frames_and_age(void)
{
    GUARD_CASE(GUARD_PREFIX "1 cross\n", GUARD_SESSION,
               1u, 0u, 1, "cross");
    GUARD_CASE(GUARD_PREFIX "9 circle\n", GUARD_SESSION,
               9u, 2000u, 1, "circle");
    GUARD_CASE(GUARD_PREFIX "10 up\n", GUARD_SESSION,
               10u, 0u, 1, "up");
    GUARD_CASE(GUARD_PREFIX "2147483647 left\n", GUARD_SESSION,
               UINT32_C(2147483647), 0u, 1, "left");
    GUARD_CASE(GUARD_PREFIX "2147483648 right\n", GUARD_SESSION,
               UINT32_C(2147483648), 0u, 1, "right");
    GUARD_CASE(GUARD_PREFIX "4294967294 down\n", GUARD_SESSION,
               UINT32_MAX - 1u, 0u, 1, "down");
    GUARD_CASE(GUARD_PREFIX "4294967295 triangle\n", GUARD_SESSION,
               UINT32_MAX, 2000u, 1, "triangle");
    GUARD_CASE(GUARD_PREFIX "0 cross\n", GUARD_SESSION,
               0u, 0u, 1, NULL);
    GUARD_CASE(GUARD_PREFIX "4294967296 cross\n", GUARD_SESSION,
               0u, 0u, 1, NULL);
    GUARD_CASE(GUARD_PREFIX "4294967297 cross\n", GUARD_SESSION,
               1u, 0u, 1, NULL);
    GUARD_CASE(GUARD_PREFIX "18446744073709551615 cross\n",
               GUARD_SESSION, UINT32_MAX, 0u, 1, NULL);
    GUARD_CASE(GUARD_PREFIX "18446744073709551616 cross\n",
               GUARD_SESSION, 0u, 0u, 1, NULL);
    GUARD_CASE(GUARD_PREFIX "-1 cross\n", GUARD_SESSION,
               UINT32_MAX, 0u, 1, NULL);
    GUARD_REJECT(GUARD_PREFIX "41 cross\n");
    GUARD_REJECT(GUARD_PREFIX "43 cross\n");
    GUARD_REJECT(GUARD_PREFIX "0 cross\n");
    GUARD_REJECT(GUARD_PREFIX "042 cross\n");
    GUARD_REJECT(GUARD_PREFIX "0000000042 cross\n");
    GUARD_REJECT(GUARD_PREFIX "+42 cross\n");
    GUARD_REJECT(GUARD_PREFIX "-42 cross\n");
    GUARD_REJECT(GUARD_PREFIX "42.0 cross\n");
    GUARD_REJECT(GUARD_PREFIX "0x2a cross\n");
    GUARD_REJECT(GUARD_PREFIX "4e1 cross\n");
    GUARD_REJECT(GUARD_PREFIX "42x cross\n");
    GUARD_REJECT(GUARD_PREFIX "4 2 cross\n");
    GUARD_REJECT(GUARD_PREFIX " cross\n");
    GUARD_REJECT(GUARD_PREFIX "4294967338 cross\n");
    GUARD_REJECT(GUARD_PREFIX "999999999999999999999999999999999999 cross\n");

    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 1999u, 1, "cross");
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 2000u, 1, "cross");
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 2001u, 1, NULL);
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, UINT32_MAX, 1, NULL);
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 43u, 0u, 1, NULL);
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 41u, 0u, 1, NULL);
}

static void guard_test_byte_lengths(void)
{
    static const char valid[] = GUARD_VALID;
    static const char trailing[] = GUARD_VALID "unrelated bytes";
    char exact[sizeof(GUARD_VALID) - 1u];
    char embedded[sizeof(GUARD_VALID) - 1u];
    char oversized[4096];
    size_t i;

    for (i = 0u; i < sizeof(valid) - 1u; ++i) {
        guard_fresh(valid, i, GUARD_SESSION, 42u, 0u, 1, NULL);
    }

    guard_fresh(valid, sizeof(valid), GUARD_SESSION, 42u, 0u, 1, NULL);
    guard_fresh(trailing, sizeof(GUARD_VALID) - 1u,
                GUARD_SESSION, 42u, 0u, 1, "cross");
    guard_fresh(trailing, sizeof(trailing) - 1u,
                GUARD_SESSION, 42u, 0u, 1, NULL);

    memcpy(exact, valid, sizeof(exact));
    guard_fresh(exact, sizeof(exact), GUARD_SESSION, 42u, 0u, 1, "cross");

    for (i = 0u; i < sizeof(embedded); ++i) {
        memcpy(embedded, valid, sizeof(embedded));
        embedded[i] = '\0';
        guard_fresh(embedded, sizeof(embedded), GUARD_SESSION,
                    42u, 0u, 1, NULL);
    }

    GUARD_REJECT(GUARD_VALID "\0");
    GUARD_REJECT(GUARD_VALID "\0extra\n");
    GUARD_REJECT(GUARD_PREFIX "42 cross\0\n");
    GUARD_REJECT(GUARD_PREFIX "42 cr\0oss\n");
    GUARD_REJECT(GUARD_PREFIX "4\0" "2 cross\n");
    GUARD_REJECT("TAP 01234567\0" "89abcdef 42 cross\n");
    GUARD_REJECT(GUARD_PREFIX "42 cr\xff" "oss\n");
    GUARD_REJECT(GUARD_PREFIX "42\xc2\xa0" "cross\n");

    memset(oversized, 'x', sizeof(oversized));
    memcpy(oversized, valid, sizeof(valid) - 1u);
    oversized[sizeof(oversized) - 1u] = '\n';
    guard_fresh(oversized, sizeof(oversized), GUARD_SESSION,
                42u, 0u, 1, NULL);

    memset(oversized, '9', sizeof(oversized));
    memcpy(oversized, GUARD_PREFIX, sizeof(GUARD_PREFIX) - 1u);
    memcpy(oversized + sizeof(oversized) - (sizeof(" cross\n") - 1u),
           " cross\n", sizeof(" cross\n") - 1u);
    guard_fresh(oversized, sizeof(oversized), GUARD_SESSION,
                42u, 0u, 1, NULL);
}

static void guard_test_grants(void)
{
    static const char valid[] = GUARD_VALID;
    static const char other[] = GUARD_PREFIX "42 circle\n";
    static const char malformed[] = GUARD_PREFIX "42 unknown\n";
    int available;

    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 0u, 0, NULL);
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 0u, -1, NULL);
    GUARD_CASE(GUARD_VALID, GUARD_SESSION, 42u, 0u, 2, NULL);

    available = 0;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);
    available = -1;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);
    available = 2;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, "cross");
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 1u, 1, &available, NULL);
    guard_expect(other, sizeof(other) - 1u, GUARD_SESSION,
                 42u, 2u, 1, &available, NULL);

    available = 1;
    guard_expect(malformed, sizeof(malformed) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, sizeof(valid) - 1u, "fedcba9876543210",
                 42u, 0u, 1, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 43u, 0u, 1, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 2001u, 1, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 0, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);

    available = 1;
    guard_expect(valid, 0u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);
    guard_expect(valid, sizeof(valid) - 1u, GUARD_SESSION,
                 42u, 0u, 1, &available, NULL);
}

static void guard_test_static_result(void)
{
    char mutable_line[] = GUARD_VALID;
    const char *saved;
    int available = 1;

    saved = guard_tap(mutable_line, sizeof(mutable_line) - 1u,
                      GUARD_SESSION, 42u, 0u, 1, &available);
    assert(available == 0);
    assert(saved != NULL);
    assert(strcmp(saved, "cross") == 0);
    memset(mutable_line, 'x', sizeof(mutable_line) - 1u);
    assert(strcmp(saved, "cross") == 0);
    ++guard_case_count;

    GUARD_CASE(GUARD_PREFIX "42 triangle\n", GUARD_SESSION,
               42u, 0u, 1, "triangle");
    assert(strcmp(saved, "cross") == 0);
}

int main(void)
{
    guard_test_buttons();
    guard_test_commands_and_spacing();
    guard_test_sessions();
    guard_test_frames_and_age();
    guard_test_byte_lengths();
    guard_test_grants();
    guard_test_static_result();
    Session session = {NULL, -1, 1, 1};
    SDL_Event event = {0};
    event.type = SDL_WINDOWEVENT;
    event.window.event = SDL_WINDOWEVENT_FOCUS_LOST;
    channel.enabled = channel.available = app.input_active = 1;
    route(&session, &event);
    assert(!session.running && !channel.available && !app.input_active);
    event.window.event = SDL_WINDOWEVENT_FOCUS_GAINED;
    route(&session, &event);
    assert(!session.running && !channel.available);
    printf("PASS guard %zu cases\n", guard_case_count);
    return 0;
}
