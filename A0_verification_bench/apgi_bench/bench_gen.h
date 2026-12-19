// bench_gen.h - deterministic, integer-only stimulus generator for the A0
// verification bench. Pure C++ (no Arduino calls) so the same file is compiled
// into the sketch AND into tests/gen_check.cpp on a PC, where its output is
// compared bit-for-bit with the Python twin in bench_plan.py.
//
// Codes are 12-bit DAC values (0..4095). Every random number comes from
// xorshift32 streams seeded from one 32-bit plan seed:
//   channel c stream : seed + 0x9E3779B9 * (c + 1)
//   timing jitter    : seed ^ 0x5BD1E995
// Gaussian noise is the Irwin-Hall sum of twelve 12-bit uniforms (mean 0,
// SD 4096 before scaling), so no floating point is involved anywhere.
#pragma once
#include <stdint.h>

enum { K_CONST = 0, K_GAUSS = 1, K_PULSE = 2, K_RPULSE = 3, K_STAIR = 4 };
enum { F_FREEZE0 = 1, F_FREEZE1 = 2 };
#define BENCH_MAX_SEG 16

// kind CONST : a = level
// kind GAUSS : a = mean, b = SD (codes)
// kind PULSE : a = mean, b = SD, c = amplitude, d = period (samples),
//              e = width (samples), f = 1 to alternate the sign each pulse.
//              The pulse occupies the LAST e samples of every period.
// kind RPULSE: a = mean, b = SD, c = amplitude, d..e = gap after each pulse
//              (uniform, samples), f = width (samples). First pulse after one gap.
// kind STAIR : a = first level, b = step, c = samples per level, d = levels;
//              a + b * ((j / c) % d), no noise (DAC -> ADC transfer sweep).
struct ChanSpec { int32_t kind, a, b, c, d, e, f; };
struct SegSpec {
  uint32_t n, period_us, jitter_us, flags, drop_every, drop_len;
  ChanSpec ch[2];
};

struct XorShift32 {
  uint32_t s;
  void seed(uint32_t v) { s = v ? v : 0x9E3779B9u; }
  uint32_t next() { uint32_t x = s; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return s = x; }
};

static inline int32_t gauss12(XorShift32 &r) {
  int32_t sum = 0;
  for (int i = 0; i < 12; i++) sum += (int32_t)(r.next() >> 20);
  return sum - 24570;                       // 12 * 4095 / 2
}

struct ChanGen {
  XorShift32 rng;
  uint32_t j;          // sample index inside the segment
  int32_t gap, left;   // RPULSE state
  uint32_t draw_gap(const ChanSpec &c) {
    uint32_t span = (uint32_t)(c.e - c.d + 1);
    return (uint32_t)c.d + (span ? rng.next() % span : 0u);
  }
  void begin(const ChanSpec &c) {
    j = 0; left = 0; gap = 0;
    if (c.kind == K_RPULSE) gap = (int32_t)draw_gap(c);
  }
  // Next code of this channel. Draw order is part of the contract with Python:
  // noise first (12 draws), then any gap draw.
  int32_t next(const ChanSpec &c) {
    int32_t v = c.a;
    if (c.kind == K_STAIR) {
      if (c.c > 0 && c.d > 0) v += c.b * (int32_t)((j / (uint32_t)c.c) % (uint32_t)c.d);
    } else if (c.kind != K_CONST) {
      int32_t g = gauss12(rng);
      v += (g * c.b + 2048) >> 12;          // arithmetic shift (GCC, ARM and x86)
    }
    if (c.kind == K_PULSE && c.d > 0) {
      uint32_t ph = j % (uint32_t)c.d;
      if (ph >= (uint32_t)(c.d - c.e)) {
        int32_t sgn = (c.f && ((j / (uint32_t)c.d) & 1u)) ? -1 : 1;
        v += sgn * c.c;
      }
    } else if (c.kind == K_RPULSE) {
      if (left > 0) { v += c.c; left--; }
      else if (gap <= 0) { v += c.c; left = c.f - 1; gap = (int32_t)draw_gap(c); }
      else gap--;
    }
    j++;
    if (v < 0) v = 0;
    if (v > 4095) v = 4095;
    return v;
  }
};

static inline bool seg_drops(const SegSpec &s, uint32_t j) {
  return s.drop_every > 0 && (j % s.drop_every) >= s.drop_every - s.drop_len;
}

static inline uint32_t seg_period(const SegSpec &s, XorShift32 &trng) {
  if (!s.jitter_us) return s.period_us;
  int32_t span = 2 * (int32_t)s.jitter_us + 1;
  int32_t off = (int32_t)(trng.next() % (uint32_t)span) - (int32_t)s.jitter_us;
  return (uint32_t)((int32_t)s.period_us + off);
}

static inline uint32_t chan_seed(uint32_t seed, int c) { return seed + 0x9E3779B9u * (uint32_t)(c + 1); }
static inline uint32_t timing_seed(uint32_t seed) { return seed ^ 0x5BD1E995u; }
