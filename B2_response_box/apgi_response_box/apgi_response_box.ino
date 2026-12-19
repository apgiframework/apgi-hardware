// apgi_response_box.ino - B2 response box, version 2 (master plan section B2), wiring profile RB-1.
//
// Wiring: four buttons from D4, D7, D11, D12 to GND (internal pull-ups).
//         Stimulus: D6 -> 330 ohm -> red LED -> GND.
//         Loopback: disconnect the button under test and wire D5 -> 1 kOhm -> that input.
//         Never let a button short a driven-high D5 to ground. Test one input at a time.
//         D11/D12 are SPI2: nothing else on SPI while this sketch runs.
//
// Version 2 fixes (master plan):
//   * every trial is a timer-driven state machine; loop() never blocks;
//   * the D6 on and off edges are scheduled in every mode (loopback included) and the pulse
//     always finishes as scheduled, whatever the response does;
//   * the first response is latched; a second key within TIE_US marks a tie;
//   * the clock is checked before arming; invalid durations are rejected with a status;
//   * HELLO is read-only.
//
// Commands (one per line):
//   HELLO
//   TRIAL id,fore_us,stim_ms,timeout_ms            LED trial (person responds)
//   LOOP  id,fore_us,delay_us,key[,stim_ms]        D5 pulls the input low delay_us after onset
//   BOUNCE id,fore_us,delay_us,key,n               D5 chatters n times (300 us) then holds low
//   SIMUL id,fore_us,delay_us,mask                 D5 wired to two inputs (two 1 kOhm): expect a tie
// Reply (one per trial, always):
//   R,id,status,key,rt_us,onset_late_us,early,n_keys,t_on_us,t_off_us,t_loop_us,edges
//     status   ok | timeout | wrong_key | tie | err_args | err_busy | err_clock
//     key      first key (0..3) or -1;  rt_us: D6 on edge -> first accepted edge
//     onset_late_us: actual minus scheduled D6 on edge (loop latency)
//     early    accepted edges during the foreperiod (anticipations)
//     n_keys   distinct keys pressed in the response window
//     t_on_us, t_off_us, t_loop_us: D6 on, D6 off and D5 low, from the trial start
//     edges    raw falling edges seen in the window (debounce check)

#include "apgi_time.h"

const char *FW = "apgi_response_box 2.0";
const int BTN[4] = {D4, D7, D11, D12};
const int PIN_STIM = D6, PIN_LOOP = D5;
const uint32_t LOCKOUT_US = 20000;     // contact-bounce lockout after an edge
const uint32_t TIE_US = 500;           // a second key within this window is a tie
const uint32_t RELEASE_US = 30000;     // D5 released this long before the box re-arms
const uint32_t BOUNCE_US = 300;

enum Mode { M_TRIAL, M_LOOP, M_BOUNCE, M_SIMUL };
enum State { IDLE, FORE, ACTIVE, RELEASE };

volatile uint32_t pressCyc[4], lastEdgeCyc[4];
volatile bool pressed[4];
volatile uint16_t earlyCount = 0, edgeCount = 0;
volatile bool armed = false, inFore = false;

struct Trial {
  long id; Mode mode;
  uint32_t fore_us, stim_us, timeout_us, delay_us, n_bounce;
  int key; uint8_t mask;
  uint32_t t0, sched_on, on, off, loop_low, first_cyc, release_at;
  bool led_on, led_done, loop_driven, latched;
  uint32_t bounce_next, bounce_left;
  int winner;
} T;
State state = IDLE;
LineReader rx;

static inline void onEdge(int i) {
  uint32_t c = cyc_now();
  if (armed) edgeCount++;
  if (cyc_to_us(c - lastEdgeCyc[i]) > LOCKOUT_US) {
    if (armed) { if (!pressed[i]) { pressCyc[i] = c; pressed[i] = true; } }
    else if (inFore) earlyCount++;
  }
  lastEdgeCyc[i] = c;
}
void isr0() { onEdge(0); }
void isr1() { onEdge(1); }
void isr2() { onEdge(2); }
void isr3() { onEdge(3); }

static uint32_t us_since(uint32_t c0, uint32_t c) { return cyc_to_us(c - c0); }

void reply(const char *status, int key, uint32_t rt, uint32_t late, uint16_t early, int nkeys, uint16_t edges) {
  char b[160];
  uint32_t ton = T.led_done || T.led_on ? us_since(T.t0, T.on) : 0;
  uint32_t toff = T.led_done ? us_since(T.t0, T.off) : 0;
  uint32_t tl = T.loop_driven ? us_since(T.t0, T.loop_low) : 0;
  snprintf(b, sizeof b, "R,%ld,%s,%d,%lu,%lu,%u,%d,%lu,%lu,%lu,%u", T.id, status, key, (unsigned long)rt,
           (unsigned long)late, early, nkeys, (unsigned long)ton, (unsigned long)toff, (unsigned long)tl, edges);
  LINK.println(b);
}

void reject(long id, const char *status) {
  Trial keep = T;
  T.id = id; T.led_on = T.led_done = T.loop_driven = false;
  reply(status, -1, 0, 0, 0, 0, 0);
  if (state != IDLE) T = keep;
}

bool clockOk() {
  uint32_t c0 = cyc_now();
  delayMicroseconds(50);
  uint32_t d = cyc_now() - c0;
  return d > 0 && g_cyc_per_us > 100.0f && g_cyc_per_us < 250.0f;
}

void startTrial(long id, Mode m, long fore, long stim_ms, long timeout_ms, long delay, long key, long extra) {
  if (state != IDLE) { reject(id, "err_busy"); return; }
  bool ok = fore >= 0 && fore <= 10000000L && stim_ms >= 1 && stim_ms <= 5000 && timeout_ms >= 1 &&
            timeout_ms <= 10000;
  if (m != M_TRIAL) ok = ok && delay >= 0 && delay < timeout_ms * 1000L;
  if (m == M_LOOP || m == M_BOUNCE) ok = ok && key >= 0 && key <= 3;
  if (m == M_BOUNCE) ok = ok && extra >= 1 && extra <= 50;
  if (m == M_SIMUL) ok = ok && key > 0 && key < 16;
  if (!ok) { reject(id, "err_args"); return; }
  if (!clockOk()) { reject(id, "err_clock"); return; }
  memset(&T, 0, sizeof T);
  T.id = id; T.mode = m; T.fore_us = fore; T.stim_us = stim_ms * 1000UL; T.timeout_us = timeout_ms * 1000UL;
  T.delay_us = delay; T.key = (m == M_SIMUL) ? -1 : key; T.mask = (m == M_SIMUL) ? key : 0;
  T.n_bounce = (m == M_BOUNCE) ? extra : 0; T.winner = -1;
  noInterrupts();
  for (int i = 0; i < 4; i++) pressed[i] = false;
  earlyCount = 0; edgeCount = 0; armed = false; inFore = true;
  interrupts();
  T.t0 = cyc_now();
  T.sched_on = T.t0 + (uint32_t)((float)fore * g_cyc_per_us);
  state = FORE;
}

void finishTrial() {
  noInterrupts();
  armed = false;
  uint32_t first = 0xFFFFFFFF; int win = -1, nk = 0;
  for (int i = 0; i < 4; i++) if (pressed[i]) { nk++; if (pressCyc[i] - T.on < first) { first = pressCyc[i] - T.on; win = i; } }
  bool tie = false;
  for (int i = 0; i < 4; i++)
    if (pressed[i] && i != win && cyc_to_us(pressCyc[i] - T.on - first) <= TIE_US) tie = true;
  uint16_t early = earlyCount, edges = edgeCount;
  interrupts();
  const char *st = win < 0 ? "timeout" : tie ? "tie" : (T.key >= 0 && win != T.key) ? "wrong_key" : "ok";
  reply(st, win, win < 0 ? 0 : cyc_to_us(first), us_since(T.sched_on, T.on), early, nk, edges);
  if (T.loop_driven) digitalWrite(PIN_LOOP, HIGH);
  T.release_at = cyc_now();
  state = RELEASE;
}

void service() {
  uint32_t now = cyc_now();
  switch (state) {
    case IDLE: return;
    case FORE:
      if ((int32_t)(now - T.sched_on) >= 0) {
        digitalWrite(PIN_STIM, HIGH);              // stimulus in every mode
        T.on = cyc_now(); T.led_on = true;
        inFore = false; armed = true;
        state = ACTIVE;
      }
      return;
    case ACTIVE: {
      uint32_t el = us_since(T.on, now);
      if (T.led_on && el >= T.stim_us) {           // the pulse always completes as scheduled
        digitalWrite(PIN_STIM, LOW); T.off = cyc_now(); T.led_on = false; T.led_done = true;
      }
      if (T.mode != M_TRIAL && !T.loop_driven && el >= T.delay_us) {
        digitalWrite(PIN_LOOP, LOW); T.loop_low = cyc_now(); T.loop_driven = true;
        if (T.mode == M_BOUNCE) { T.bounce_left = 2 * T.n_bounce; T.bounce_next = T.loop_low; }
      }
      if (T.mode == M_BOUNCE && T.bounce_left && us_since(T.bounce_next, now) >= BOUNCE_US) {
        T.bounce_left--;                               // chatter: toggle, ending low
        digitalWrite(PIN_LOOP, (T.bounce_left & 1) ? HIGH : LOW);
        T.bounce_next = now;
      }
      if (!T.latched) {
        noInterrupts();
        for (int i = 0; i < 4; i++) if (pressed[i]) { T.latched = true; T.first_cyc = pressCyc[i]; }
        interrupts();
      }
      bool responded = T.latched && us_since(T.first_cyc, now) > TIE_US && T.bounce_left == 0;
      bool timed_out = el >= T.timeout_us;
      if ((responded || timed_out) && T.led_done) finishTrial();
      return;
    }
    case RELEASE:
      if (us_since(T.release_at, now) >= RELEASE_US) state = IDLE;
      return;
  }
}

void handle(char *cmd) {
  if (!strcmp(cmd, "HELLO")) {
    char b[280];
    snprintf(b, sizeof b, "H,fw=%s,cyc_per_us=%ld,keys=D4;D7;D11;D12,stim=D6,loop=D5,lockout_us=%lu,tie_us=%lu,"
             "state=%d,%s", FW, (long)(g_cyc_per_us + 0.5f), (unsigned long)LOCKOUT_US, (unsigned long)TIE_US, state,
             APGI_BUILD_INFO);
    LINK.println(b);
    return;
  }
  Mode m;
  char *args;
  if (!strncmp(cmd, "TRIAL ", 6)) { m = M_TRIAL; args = cmd + 6; }
  else if (!strncmp(cmd, "LOOP ", 5)) { m = M_LOOP; args = cmd + 5; }
  else if (!strncmp(cmd, "BOUNCE ", 7)) { m = M_BOUNCE; args = cmd + 7; }
  else if (!strncmp(cmd, "SIMUL ", 6)) { m = M_SIMUL; args = cmd + 6; }
  else return;
  long v[5] = {0, 0, 0, 0, 0}; int n = 0;
  for (char *p = strtok(args, ","); p && n < 5; p = strtok(nullptr, ",")) v[n++] = atol(p);
  bool ok = (m == M_TRIAL && n == 4) || (m == M_LOOP && n >= 4) || (m == M_BOUNCE && n == 5) ||
            (m == M_SIMUL && n == 4);
  if (!ok) { reject(v[0], "err_args"); return; }
  long timeout_ms = v[2] / 1000 + 500;               // loopback modes: window = delay + 500 ms
  if (m == M_TRIAL) startTrial(v[0], m, v[1], v[2], v[3], 0, -1, 0);
  else if (m == M_LOOP) startTrial(v[0], m, v[1], n == 5 ? v[4] : 200, timeout_ms, v[2], v[3], 0);
  else if (m == M_BOUNCE) startTrial(v[0], m, v[1], 200, timeout_ms, v[2], v[3], v[4]);
  else startTrial(v[0], m, v[1], 200, timeout_ms, v[2], v[3], 0);
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  pinMode(PIN_STIM, OUTPUT); digitalWrite(PIN_STIM, LOW);
  pinMode(PIN_LOOP, OUTPUT); digitalWrite(PIN_LOOP, HIGH);   // idle high = "not pressed"
  void (*isrs[4])() = {isr0, isr1, isr2, isr3};
  for (int i = 0; i < 4; i++) {
    pinMode(BTN[i], INPUT_PULLUP);
    lastEdgeCyc[i] = cyc_now();
    attachInterrupt(digitalPinToInterrupt(BTN[i]), isrs[i], FALLING);
  }
  handle((char *)"HELLO");
}

void loop() {
  while (rx.poll(LINK)) handle(rx.buf);
  service();
}
