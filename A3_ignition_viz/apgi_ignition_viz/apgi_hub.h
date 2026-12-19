// apgi_hub.h - acquisition firmware shared by A1 (apgi_sensor_hub), A3 (apgi_ignition_viz)
// and A5 (same sketch as A1). Arduino UNO Q, STM32U585, all I/O at 3.3 V.
// Keep this file byte-identical in both sketch folders (tests/test_common.py checks it).
//
// Master plan rules implemented here:
//   * the MCU runs no model: it acquires, timestamps and drives outputs only;
//   * every frame carries boot ID, sequence number, acquisition timestamp, valid mask,
//     overflow count and the accepted rate; all channels are read into a struct
//     before anything is printed (one write per frame);
//   * HELLO is read-only; streaming starts only on START; configuration commands are
//     refused while streaming;
//   * unwired channels and their interrupts stay disabled (PROFILE / CH).
// Protocol: see common/frames.py.
#pragma once
#include "apgi_time.h"

#ifndef APGI_DISPLAY
#define APGI_DISPLAY 0
#endif
#if APGI_DISPLAY
#include "Arduino_LED_Matrix.h"
#endif

// ---- pins (S-1 and HY-1 wiring cards) ----
const int PIN_A2 = A2, PIN_A3 = A3, PIN_A4 = A4, PIN_A1 = A1;
const int PIN_TOUCH = D2, PIN_VIB = D12, PIN_TRIG = D7, PIN_ECHO = D4;
const int PIN_EVENT_LED = D6;

enum { B_A2 = 0, B_A3, B_A4, B_A1, B_TOUCH, B_VIB, B_DIST };
const uint8_t PROFILE_S1 = (1 << B_A2) | (1 << B_A3) | (1 << B_TOUCH);   // A4 thermistor: CH: after BC-8
const uint8_t PROFILE_HY1 = (1 << B_A2) | (1 << B_A3);

const uint32_t PING_PERIOD_MS = 60, ECHO_TIMEOUT_US = 30000, DIST_MAX_AGE_MS = 200;
const uint32_t VIB_DEBOUNCE_US = 5000, EVENT_FLASH_MS = 120;
const int DAC_MID = 2048, DIAG_STEP = 400;
const uint32_t DIAG_MS = 200;

struct Frame {
  uint32_t seq, t_us, ovf;
  uint16_t adc[4];          // A2, A3, A4, A1
  uint8_t touch, mask;
  uint32_t vib;
  int32_t dist_mm;
  uint32_t dist_age_ms;
};

static uint32_t g_boot = 0, g_seq = 0, g_ovf = 0;
static uint32_t g_period_ms = 10, g_next_us = 0;
static uint8_t g_enabled = PROFILE_S1;
static const char *g_profile = "S1";
static bool g_streaming = false;
static uint32_t g_led_until = 0;

// HY-1 generator and fault injection (A5)
static bool g_gen = false; static int g_gen_sd = 0; static int g_dac = DAC_MID;
static uint32_t g_diag_until = 0;
enum { INJ_NONE = 0, INJ_DEAD, INJ_STUCK, INJ_MISSING };
static uint8_t g_inj[2] = {INJ_NONE, INJ_NONE};
static uint16_t g_stuck_val[2] = {0, 0};
static uint16_t g_last_adc[4] = {0, 0, 0, 0};

// interrupt-fed channels
static volatile uint32_t g_vib_count = 0, g_vib_last_us = 0;
static volatile uint32_t g_echo_rise = 0, g_echo_width = 0;
static volatile bool g_echo_rising = false, g_echo_done = false;
static uint32_t g_ping_sent = 0, g_last_ping_ms = 0, g_last_echo_ms = 0;
static bool g_ping_pending = false;
static int32_t g_dist_mm = -1;

#if APGI_DISPLAY
static Arduino_LED_Matrix g_matrix;
static int16_t g_hist[13] = {0};          // margin in milli-AU, newest on the right
const int16_t MARGIN_FULL_SCALE = 500;    // 0.5 AU fills four rows
#endif

static LineReader g_rx;

static void isr_vib() {
  uint32_t now = micros();
  if (now - g_vib_last_us > VIB_DEBOUNCE_US) g_vib_count++;
  g_vib_last_us = now;
}
static void isr_echo() {
  uint32_t c = cyc_now();
  if (digitalRead(PIN_ECHO)) { g_echo_rise = c; g_echo_rising = true; }
  else if (g_echo_rising) { g_echo_width = c - g_echo_rise; g_echo_rising = false; g_echo_done = true; }
}

static uint32_t make_boot_id() {
  // No hardware RNG is assumed: hash ADC LSB noise and timer jitter. Unique per reset
  // with high probability; the host also treats any seq/time discontinuity as a new segment.
  uint32_t h = 2166136261u ^ cyc_now();
  for (int i = 0; i < 64; i++) {
    h ^= (uint32_t)analogRead(i & 1 ? A4 : A5) + (micros() << 7) + cyc_now();
    h *= 16777619u;
  }
  return h ? h : 1;
}

static void apply_channels() {
  detachInterrupt(digitalPinToInterrupt(PIN_VIB));
  detachInterrupt(digitalPinToInterrupt(PIN_ECHO));
  pinMode(PIN_TOUCH, INPUT);
  if (g_enabled & (1 << B_VIB)) {
    pinMode(PIN_VIB, INPUT_PULLUP);                       // dry-contact switch D12 -> GND
    attachInterrupt(digitalPinToInterrupt(PIN_VIB), isr_vib, FALLING);
  }
  if (g_enabled & (1 << B_DIST)) {
    pinMode(PIN_ECHO, INPUT);                             // only through a rated level translator
    pinMode(PIN_TRIG, OUTPUT); digitalWrite(PIN_TRIG, LOW);
    attachInterrupt(digitalPinToInterrupt(PIN_ECHO), isr_echo, CHANGE);
  }
}

static void say_hello() {
  char b[320];
  snprintf(b, sizeof b, "H,fw=%s,build=%s,boot=%08lx,period_ms=%lu,profile=%s,enabled=0x%02x,streaming=%d,"
           "display=%d,outputs=D6:event_led%s,cyc_per_us=%ld,%s",
           FW, BUILD, (unsigned long)g_boot, (unsigned long)g_period_ms, g_profile, g_enabled, g_streaming ? 1 : 0,
           APGI_DISPLAY, APGI_DISPLAY ? ";matrix:margin" : "", (long)(g_cyc_per_us + 0.5f), APGI_BUILD_INFO);
  LINK.println(b);
}

static void ack(const char *cmd, const char *res, const char *detail = "") {
  LINK.print("A,"); LINK.print(cmd); LINK.print(','); LINK.print(res);
  if (*detail) { LINK.print(','); LINK.print(detail); }
  LINK.println();
}

static void set_dac(int code) {
  g_dac = code < 0 ? 0 : (code > 4095 ? 4095 : code);
  analogWrite(DAC0, g_dac);
}

#if APGI_DISPLAY
static void draw_matrix() {
  uint8_t px[8][13];
  memset(px, 0, sizeof px);
  for (int c = 0; c < 13; c++) {
    int m = g_hist[c];
    int rows = (abs(m) * 4 + MARGIN_FULL_SCALE - 1) / MARGIN_FULL_SCALE;   // ceil, 0..4
    if (rows > 4) rows = 4;
    for (int r = 0; r < rows; r++) {
      if (m > 0) px[3 - r][c] = 1;        // rows 0-3: S above theta_eff
      else px[4 + r][c] = 1;              // rows 4-7: below
    }
  }
  g_matrix.loadPixels(&px[0][0], 104);
}
#endif

static void handle(char *cmd) {
  if (!strcmp(cmd, "HELLO")) { say_hello(); return; }
  if (!strcmp(cmd, "START")) {
    g_seq = 0; g_ovf = 0; g_next_us = micros(); g_streaming = true; ack("START", "ok"); return;
  }
  if (!strcmp(cmd, "STOP")) { g_streaming = false; ack("STOP", "ok"); return; }
  if (!strncmp(cmd, "EV:", 3)) {                          // event LED: measured edge goes to the event log
    uint32_t t_cmd = micros();
    digitalWrite(PIN_EVENT_LED, HIGH);
    uint32_t t_led = micros();
    g_led_until = millis() + EVENT_FLASH_MS;
    char b[64];
    snprintf(b, sizeof b, "E,%08lx,%ld,%lu,%lu", (unsigned long)g_boot, atol(cmd + 3),
             (unsigned long)t_cmd, (unsigned long)t_led);
    LINK.println(b);
    return;
  }
#if APGI_DISPLAY
  if (!strncmp(cmd, "X:", 2)) {                           // display channel, never echoed
    long m = atol(cmd + 2);
    for (int c = 0; c < 12; c++) g_hist[c] = g_hist[c + 1];
    g_hist[12] = (int16_t)(m > 32000 ? 32000 : (m < -32000 ? -32000 : m));
    draw_matrix();
    return;
  }
#endif
  if (!strcmp(cmd, "DIAG")) {
    set_dac(DAC_MID + DIAG_STEP); g_diag_until = millis() + DIAG_MS; ack("DIAG", "ok"); return;
  }
  if (!strncmp(cmd, "GEN:", 4)) {
    if (!strcmp(cmd + 4, "OFF")) { g_gen = false; set_dac(DAC_MID); ack("GEN", "ok", "off"); return; }
    char *comma = strchr(cmd + 4, ',');
    int sd = atoi(cmd + 4);
    if (sd < 0 || sd > 800) { ack("GEN", "err", "sd 0..800"); return; }
    if (comma) rng_seed((uint32_t)strtoul(comma + 1, nullptr, 10));
    g_gen_sd = sd; g_gen = true; ack("GEN", "ok"); return;
  }
  if (!strncmp(cmd, "INJ:", 4)) {
    int ch = atoi(cmd + 4);
    char *m = strchr(cmd + 4, ',');
    if ((ch != 0 && ch != 1) || !m) { ack("INJ", "err", "INJ:<0|1>,<none|dead|stuck|missing>"); return; }
    m++;
    uint8_t mode = !strcmp(m, "dead") ? INJ_DEAD : !strcmp(m, "stuck") ? INJ_STUCK
                 : !strcmp(m, "missing") ? INJ_MISSING : INJ_NONE;
    g_stuck_val[ch] = g_last_adc[ch];
    g_inj[ch] = mode; ack("INJ", "ok", m); return;
  }
  // configuration: refused while streaming
  if (g_streaming) { ack(cmd, "err", "streaming"); return; }
  if (!strncmp(cmd, "RATE:", 5)) {
    long r = atol(cmd + 5);
    if (r < 5 || r > 1000) { ack("RATE", "err", "5..1000"); return; }
    g_period_ms = (uint32_t)r; ack("RATE", "ok"); return;
  }
  if (!strncmp(cmd, "PROFILE:", 8)) {
    if (!strcmp(cmd + 8, "S1")) { g_enabled = PROFILE_S1; g_profile = "S1"; }
    else if (!strcmp(cmd + 8, "HY1")) { g_enabled = PROFILE_HY1; g_profile = "HY1"; }
    else { ack("PROFILE", "err", "S1|HY1"); return; }
    apply_channels(); ack("PROFILE", "ok", g_profile); return;
  }
  if (!strncmp(cmd, "CH:", 3)) {
    g_enabled = (uint8_t)strtoul(cmd + 3, nullptr, 16); g_profile = "custom";
    apply_channels(); ack("CH", "ok"); return;
  }
  ack(cmd, "err", "unknown");
}

static void service_ping(uint32_t now_ms) {
  if (!(g_enabled & (1 << B_DIST))) return;
  if (g_echo_done) {
    noInterrupts(); uint32_t w = g_echo_width; g_echo_done = false; interrupts();
    g_dist_mm = (int32_t)(cyc_to_us(w) * 0.1715f);
    g_last_echo_ms = now_ms; g_ping_pending = false;
  }
  if (g_ping_pending && cyc_to_us(cyc_now() - g_ping_sent) > ECHO_TIMEOUT_US + 1000) g_ping_pending = false;
  if (!g_ping_pending && now_ms - g_last_ping_ms >= PING_PERIOD_MS) {
    g_last_ping_ms = now_ms;
    digitalWrite(PIN_TRIG, HIGH);
    uint32_t c0 = cyc_now(); while (cyc_to_us(cyc_now() - c0) < 10) {}
    digitalWrite(PIN_TRIG, LOW);
    g_ping_sent = cyc_now(); g_ping_pending = true;
  }
}

static void acquire_and_send() {
  Frame f;
  f.t_us = micros();                                     // timestamp at acquisition
  const int pins[4] = {PIN_A2, PIN_A3, PIN_A4, PIN_A1};
  uint8_t mask = 0;
  for (int i = 0; i < 4; i++) {
    if (g_enabled & (1 << i)) { f.adc[i] = (uint16_t)analogRead(pins[i]); mask |= 1 << i; }
    else f.adc[i] = 0;
  }
  for (int ch = 0; ch < 2; ch++) {                       // injected faults (A5), host logs what it injected
    if (g_inj[ch] == INJ_DEAD) f.adc[ch] = 0;
    else if (g_inj[ch] == INJ_STUCK) f.adc[ch] = g_stuck_val[ch];
    else if (g_inj[ch] == INJ_MISSING) { f.adc[ch] = 0; mask &= ~(1 << ch); }
  }
  for (int i = 0; i < 4; i++) g_last_adc[i] = f.adc[i];
  f.touch = (g_enabled & (1 << B_TOUCH)) ? (uint8_t)digitalRead(PIN_TOUCH) : 0;
  if (g_enabled & (1 << B_TOUCH)) mask |= 1 << B_TOUCH;
  noInterrupts(); f.vib = g_vib_count; g_vib_count = 0; interrupts();
  if (g_enabled & (1 << B_VIB)) mask |= 1 << B_VIB;
  uint32_t now_ms = millis();
  f.dist_mm = g_dist_mm;
  f.dist_age_ms = g_dist_mm < 0 ? 0xFFFFFFFFu : now_ms - g_last_echo_ms;
  if ((g_enabled & (1 << B_DIST)) && g_dist_mm >= 0 && f.dist_age_ms <= DIST_MAX_AGE_MS) mask |= 1 << B_DIST;
  f.mask = mask;
  f.seq = g_seq++;
  f.ovf = g_ovf;
  char b[120];
  int n = snprintf(b, sizeof b, "D,%08lx,%lu,%lu,%x,%lu,%lu,%u,%u,%u,%u,%u,%lu,%ld,%lu\n",
                   (unsigned long)g_boot, (unsigned long)f.seq, (unsigned long)f.t_us, f.mask,
                   (unsigned long)f.ovf, (unsigned long)g_period_ms, f.adc[0], f.adc[1], f.adc[2], f.adc[3],
                   f.touch, (unsigned long)f.vib, (long)f.dist_mm,
                   (unsigned long)(f.dist_age_ms == 0xFFFFFFFFu ? 0 : f.dist_age_ms));
  LINK.write((const uint8_t *)b, n);
  // next DAC code (HY-1 generator) is set after acquisition, so it settles for a full period
  if (g_gen && !g_diag_until) set_dac(DAC_MID + (int)lroundf(g_gen_sd * rng_gauss()));
}

static void hub_setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  analogReadResolution(12);
  analogWriteResolution(12);
  pinMode(PIN_EVENT_LED, OUTPUT); digitalWrite(PIN_EVENT_LED, LOW);
  g_boot = make_boot_id();
  apply_channels();
#if APGI_DISPLAY
  g_matrix.begin(); g_matrix.clear();
#endif
  say_hello();                                           // metadata only; streaming waits for START
}

static void hub_loop() {
  while (g_rx.poll(LINK)) handle(g_rx.buf);
  uint32_t now_ms = millis();
  digitalWrite(PIN_EVENT_LED, (int32_t)(g_led_until - now_ms) > 0 ? HIGH : LOW);
  if (g_diag_until && (int32_t)(g_diag_until - now_ms) <= 0) {
    g_diag_until = 0; set_dac(DAC_MID); ack("DIAG", "done");
  }
  service_ping(now_ms);
  if (!g_streaming) return;
  uint32_t now = micros();
  uint32_t period_us = g_period_ms * 1000u;
  if ((int32_t)(now - g_next_us) >= 0) {
    uint32_t late = now - g_next_us;
    if (late >= period_us) {                             // fell behind: count lost frames, resync
      g_ovf += late / period_us;
      g_next_us = now;
    }
    g_next_us += period_us;
    acquire_and_send();
  }
}
