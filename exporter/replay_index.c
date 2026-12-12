/* Offline bit index for Awesomenauts main blocks. No game code or game process.
 * See nautsexport/blocks.py for the reference decoder. Keep offsets in bits.
 * A track stores a presence bit, a count, then fixed-size (9-bit time,value)
 * pairs. Only read fields that determine lengths. Don't materialize keyframes.
 */
#include <stdint.h>
#include <stddef.h>

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API
#endif

typedef struct {
    const uint8_t *bytes;
    uint32_t pos, limit;
} Reader;

typedef struct {
    uint32_t entry, life, id, hp, anim, damage, effects;
} Life;

/* All calls use 1..16 bits. A failed read latches the cursor past the end
 * and returns zero, so truncated counts can't drive unbounded iterations. */
static inline void skip(Reader *r, uint32_t n) {
    if (r->pos > r->limit || n > r->limit - r->pos) r->pos = r->limit + 1;
    else r->pos += n;
}
static inline uint32_t take(Reader *r, uint32_t n) {
    uint32_t p = r->pos;
    skip(r, n);
    if (r->pos > r->limit) return 0;
    const uint8_t *b = r->bytes + (p >> 3);
    uint32_t w = b[0], end = (p & 7) + n;
    if (end > 8) w |= (uint32_t)b[1] << 8;
    if (end > 16) w |= (uint32_t)b[2] << 16;
    return (w >> (p & 7)) & ((1u << n) - 1);
}
static void track(Reader *r, unsigned count, unsigned width) {
    if (take(r, 1)) skip(r, take(r, count) * (9 + width));
}
static int switches(Reader *r, unsigned bits) {
    unsigned on = take(r, 1);
    unsigned count = take(r, bits);
    skip(r, count * 9);
    return on || count;
}
static int entity(Reader *r) {
    int dynamic = take(r, 1);
    skip(r, dynamic ? 13 : 23);
    return dynamic;
}
static int string(Reader *r) {
    uint32_t start = r->pos;
    while (take(r, 8)) {}
    return r->pos - start > 8;
}
static void scaled(Reader *r, unsigned bits) {
    if (take(r, 1)) skip(r, bits);
}

static int life(Reader *r, Life *o, int legacy) {
    static const unsigned states[] = {6,2,2,4,4,4,5,4,5,1};
    o->life = r->pos;
    skip(r, 18 + 7 + 26);
    int named = string(r);
    string(r);
    skip(r, 1);
    if (take(r, 1)) {
        for (int i=0; i<4; ++i) track(r, 5, 14);
        for (int i=0; i<3; ++i) track(r, 5, 8);
        for (int i=0; i<3; ++i) track(r, 5, 7);
        for (int i=0; i<3; ++i) track(r, 5, 5);
    }
    skip(r, 6);
    o->id = r->pos;
    int dynamic = entity(r);
    track(r, 7, 26);  /* position */
    track(r, legacy ? 4 : 8, 7);
    for (int i=0; i<10; ++i) switches(r, states[i]);
    o->hp = r->pos;
    track(r, 3, 13);
    track(r, 7, 13);
    track(r, 6, 5);
    for (unsigned n=take(r, 3); n; --n) {
        if (switches(r, 2)) {
            skip(r, 24);
            track(r, 2, 5);
            track(r, 5, 7);
        }
    }
    o->anim = r->pos;
    for (unsigned n=take(r, 7); n; --n) {
        skip(r, 31);
        scaled(r, 7);
        scaled(r, 6);
    }
    o->damage = r->pos;
    for (unsigned n=take(r, 10); n; --n) {
        skip(r, 36);
        entity(r);
        entity(r);
    }
    o->effects = r->pos;
    for (unsigned n=take(r, 7); n; --n) {
        skip(r, 40);
        scaled(r, 6);
        track(r, 4, 7);
        skip(r, 14);
        if (!take(r, 1)) skip(r, 1);
        track(r, 9, 20);
        track(r, 8, 7);
    }
    for (unsigned n=take(r, 2); n; --n) {
        skip(r, 22);
        track(r, 2, 14);
        track(r, 2, 14);
        skip(r, 4);
    }
    for (unsigned n=take(r, legacy ? 4 : 6); n; --n) {
        skip(r, 40);
        track(r, 7, 9);
    }
    return named && dynamic;
}

static void structures(Reader *r, int timed) {
    for (unsigned n=take(r, timed ? 6 : 3); n; --n) {
        if (timed) skip(r, 18);
        entity(r);
        skip(r, 10);
        track(r, 8, 7);
        track(r, 8, 4);
        skip(r, 34);
        track(r, 3, 14);
        if (timed) {
            track(r, 8, 7);
            switches(r, 4);
            skip(r, 6);
            track(r, 5, 14);
        }
    }
}
static void world(Reader *r, int legacy) {
    structures(r, 1);
    structures(r, 0);
    for (unsigned n=take(r, 5); n; --n) {
        skip(r, 28);
        unsigned ids = legacy ? 1 : take(r, 4);
        skip(r, 14 * (ids + 2));
        track(r, 5, 26);
        track(r, 5, 26);
    }
    for (unsigned n=take(r, 6); n; --n) {
        for (unsigned k=take(r, 7); k; --k) track(r, 10, 32);
        track(r, 7, 3);
        skip(r, 2);
        track(r, 5, 14);
        track(r, 5, 5);
        skip(r, 19);
        track(r, 5, 14);
        track(r, 5, 14);
    }
    for (unsigned n=take(r, 10); n; --n) { /* world effects */
        skip(r, 42);
        scaled(r, 10);
        skip(r, 17);
        track(r, 7, 26);
        track(r, 8, 6);
        switches(r, 2);
        track(r, 3, 2);
    }
    for (unsigned n=take(r, 10); n; --n) { /* sprites */
        skip(r, 32);
        scaled(r, 10);
        skip(r, 16);
        track(r, 7, 26);
        track(r, 8, 6);
        switches(r, 2);
        skip(r, 73);
    }
    for (unsigned n=take(r, 4); n; --n) {
        skip(r, 48);
        track(r, 4, 16);
        track(r, 4, 6);
        skip(r, 1);
    }
    for (unsigned n=take(r, 8); n; --n) { string(r); track(r, 7, 4); }
    for (unsigned n=take(r, 4); n; --n) { string(r); switches(r, 5); }
    for (unsigned n=take(r, 8); n; --n) {
        skip(r, legacy ? 50 : 51);
        track(r, 5, 16);
        track(r, 5, 6);
        skip(r, 1);
    }
    for (unsigned n=take(r, 4); n; --n) {
        skip(r, 18);
        track(r, 5, 16);
        string(r);
    }
}

/* Return player count, -1 for malformed input, -2 for insufficient output.
 * The Python decoder resumes at the event count and validates the tail. */
API int replay_index_v1(const uint8_t *data, size_t size, unsigned id_bits,
                        Life *out, unsigned capacity, uint32_t *events) {
    if (size > UINT32_MAX / 8 || (id_bits != 30 && id_bits != 64)) return -1;
    Reader r = {data, 0, (uint32_t)size * 8};
    unsigned fmt = take(&r, 16);
    if (fmt != 27 && fmt != 32) return -1;
    if (fmt == 32) skip(&r, id_bits + 48);
    skip(&r, 23);
    for (int i=0; i<2; ++i) {
        track(&r, 2, 5);
        track(&r, 4, 14);
        track(&r, 2, 14);
    }
    unsigned count = 0;
    for (unsigned n=take(&r, 16); n && r.pos < r.limit; --n) {
        skip(&r, 18);
        if (fmt == 32) {
            skip(&r, id_bits);
            scaled(&r, 64);
        }
        uint32_t entry = r.pos;
        entity(&r);
        track(&r, 4, 10);
        for (unsigned k=take(&r, 4); k; --k) {
            Life row;
            row.entry = entry;
            if (life(&r, &row, fmt == 27)) {
                if (count >= capacity) return -2;
                out[count++] = row;
            }
        }
    }
    world(&r, fmt == 27);
    if (r.pos >= r.limit) return -1;
    *events = r.pos;
    return (int)count;
}
