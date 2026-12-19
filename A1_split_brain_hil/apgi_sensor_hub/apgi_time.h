// apgi_time.h - microsecond timing on the STM32U585 (Cortex-M33) for APGI apps.
// Uses the DWT cycle counter: 32-bit, ~6 ns resolution at 160 MHz, wraps every
// ~26.8 s, so use it only for intervals shorter than that (unsigned subtraction
// handles a single wrap). Cycles per microsecond are measured at start-up
// against millis(), so no clock constant has to be known.
#pragma once
#include <Arduino.h>

#define APGI_DEMCR      (*(volatile uint32_t *)0xE000EDFCu)
#define APGI_DWT_CTRL   (*(volatile uint32_t *)0xE0001000u)
#define APGI_DWT_CYCCNT (*(volatile uint32_t *)0xE0001004u)

// ---- build information, appended to every HELLO reply ------------------------------
// The core version comes from tools/compile_sketches.sh (CI), which passes
// -DAPGI_CORE_MAJOR=x -DAPGI_CORE_MINOR=y -DAPGI_CORE_PATCH=z (numbers, so no quoting
// problems). A build from the IDE reports "unknown": record the IDE's arduino:zephyr
// version by hand. The Zephyr kernel version comes from <zephyr/version.h> when the core
// exposes it to sketches.
#define APGI_STR_(x) #x
#define APGI_STR(x) APGI_STR_(x)
#if defined(APGI_CORE_MAJOR) && defined(APGI_CORE_MINOR) && defined(APGI_CORE_PATCH)
#define APGI_CORE_VERSION \
  "arduino:zephyr@" APGI_STR(APGI_CORE_MAJOR) "." APGI_STR(APGI_CORE_MINOR) "." APGI_STR(APGI_CORE_PATCH)
#else
#define APGI_CORE_VERSION "unknown"
#endif
#if defined(__has_include)
#if __has_include(<zephyr/version.h>)
#include <zephyr/version.h>
#endif
#endif
#ifdef KERNEL_VERSION_STRING
#define APGI_ZEPHYR_VERSION KERNEL_VERSION_STRING
#else
#define APGI_ZEPHYR_VERSION "unknown"
#endif
static const char APGI_BUILD_INFO[] =
    "core=" APGI_CORE_VERSION ",zephyr=" APGI_ZEPHYR_VERSION ",built=" __DATE__ " " __TIME__;

static float g_cyc_per_us = 160.0f;

static inline uint32_t cyc_now() { return APGI_DWT_CYCCNT; }

static inline void cyc_init() {
  APGI_DEMCR |= (1u << 24);      // TRCENA: enable DWT
  APGI_DWT_CYCCNT = 0;
  APGI_DWT_CTRL |= 1u;           // CYCCNTENA
  uint32_t m0 = millis();
  while (millis() == m0) {}      // align to a millisecond edge
  uint32_t c0 = cyc_now(); m0 = millis();
  while (millis() - m0 < 200) {}
  uint32_t c1 = cyc_now();
  g_cyc_per_us = (float)(c1 - c0) / 200000.0f;
}

static inline uint32_t cyc_to_us(uint32_t cycles) {
  return (uint32_t)((float)cycles / g_cyc_per_us + 0.5f);
}

// The internal MCU<->Linux UART (LPUART1 <-> /dev/ttyHS1).
// arduino:zephyr 1.0.0 to 1.2.x define ARDUINO_ROUTER_SERIAL = Serial2 = LPUART1
// (checked in the core source, Dec 2026); very old cores exposed it as Serial1.
// Nothing else claims LPUART1 unless the sketch includes Arduino_RouterBridge,
// so do not include it in Path B sketches.
// Startup gate: with Tools > Startup mode = "Wait for Linux" (the default) the
// MCU loader does not run setup() until Linux raises gpiochip1 line 70. Stopping
// arduino-router resets the MCU and lowers that line, so always free the UART
// with tools/link.sh take (it raises the line again), or build the sketch with
// Tools > Startup mode > Immediate.
// LINK_BAUD must match DEFAULT_BAUD in common/apgi_link.py and the stty in link.sh.
#ifdef ARDUINO_ROUTER_SERIAL
#define LINK ARDUINO_ROUTER_SERIAL
#else
#define LINK Serial1
#endif
#define LINK_BAUD 115200

// Small deterministic PRNG (xorshift32) so runs are reproducible from a seed.
static uint32_t g_rng = 0x9E3779B9u;
static inline void rng_seed(uint32_t s) { g_rng = s ? s : 0x9E3779B9u; }
static inline uint32_t rng_u32() {
  uint32_t x = g_rng; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return g_rng = x;
}
static inline float rng_u01() { return (rng_u32() >> 8) * (1.0f / 16777216.0f); }
static inline float rng_gauss() {               // Box-Muller
  float u1 = rng_u01(); if (u1 < 1e-7f) u1 = 1e-7f;
  float u2 = rng_u01();
  return sqrtf(-2.0f * logf(u1)) * cosf(6.2831853f * u2);
}

// Non-blocking line reader for commands from Linux.
struct LineReader {
  char buf[48]; size_t len = 0;
  // Returns true when a full line is in buf (NUL-terminated).
  bool poll(Stream &io) {
    while (io.available() > 0) {
      char c = (char)io.read();
      if (c == '\r') continue;
      if (c == '\n') { buf[len] = 0; bool ok = len > 0; len = 0; if (ok) return true; continue; }
      if (len < sizeof(buf) - 1) buf[len++] = c; else len = 0;
    }
    return false;
  }
};
