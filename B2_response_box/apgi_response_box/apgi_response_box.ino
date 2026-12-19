// apgi_response_box.ino - B2: low-latency response box for the UNO Q.
// Stimulus onset and button presses are stamped on the same DWT cycle counter
// (~6 ns ticks), so reaction times carry microseconds of box error.
//
// Wiring: 4 big buttons between D4/D7/D11/D12 and GND (internal pull-ups).
//         Stimulus LED: D6 -> 330 ohm -> red LED -> GND.
//         Loopback self-test: a jumper from D5 to D4 (button 0 input).
//
// Commands from Linux:
//   TRIAL id,foreperiod_us,stim_ms,timeout_ms   LED trial, waits for the first press
//   LOOP  id,foreperiod_us,delay_us             loopback: D5 pulls button 0 low delay_us after onset
//   HELLO
// Reply per trial:
//   R,id,button,rt_us,onset_late_us,early_presses
//     button = 0..3, or -1 on timeout; rt_us from actual LED onset to first press edge
//     onset_late_us = actual onset minus scheduled onset (loop latency, should be a few us)
//     early_presses = presses during the foreperiod (anticipations)

#include "apgi_time.h"

const char *FW = "apgi_response_box 1.0";
const int BTN[4] = {D4, D7, D11, D12};
const int PIN_STIM = D6, PIN_LOOP = D5;
const uint32_t LOCKOUT_US = 20000;            // contact-bounce lockout after an edge

volatile uint32_t pressCyc[4], lastEdgeCyc[4];
volatile bool pressed[4];
volatile uint8_t earlyCount = 0;
volatile bool armed = false;                   // true after onset
LineReader rx;

static inline void onEdge(int i) {
  uint32_t c = cyc_now();
  if (cyc_to_us(c - lastEdgeCyc[i]) > LOCKOUT_US) {
    if (armed) { if (!pressed[i]) { pressCyc[i] = c; pressed[i] = true; } }
    else earlyCount++;
  }
  lastEdgeCyc[i] = c;
}
void isr0() { onEdge(0); }
void isr1() { onEdge(1); }
void isr2() { onEdge(2); }
void isr3() { onEdge(3); }

void busyWaitUs(uint32_t us) { uint32_t c0 = cyc_now(); while (cyc_to_us(cyc_now() - c0) < us) {} }

void runTrial(long id, uint32_t foreUs, uint32_t stimMs, uint32_t timeoutMs, bool loopback, uint32_t loopDelayUs) {
  noInterrupts();
  for (int i = 0; i < 4; i++) pressed[i] = false;
  earlyCount = 0; armed = false;
  interrupts();

  uint32_t t0 = cyc_now();
  while (cyc_to_us(cyc_now() - t0) < foreUs) {}           // foreperiod
  uint32_t scheduled = t0 + (uint32_t)(foreUs * g_cyc_per_us);
  if (!loopback) digitalWrite(PIN_STIM, HIGH);
  uint32_t onset = cyc_now();
  armed = true;
  uint32_t lateUs = cyc_to_us(onset - scheduled);

  if (loopback) { busyWaitUs(loopDelayUs); digitalWrite(PIN_LOOP, LOW); }

  int winner = -1; uint32_t rtUs = 0;
  uint32_t stimOff = stimMs * 1000u, timeout = timeoutMs * 1000u;
  bool ledOn = !loopback;
  while (true) {
    uint32_t el = cyc_to_us(cyc_now() - onset);
    if (ledOn && el >= stimOff) { digitalWrite(PIN_STIM, LOW); ledOn = false; }
    noInterrupts();
    uint32_t best = 0xFFFFFFFF;
    for (int i = 0; i < 4; i++)
      if (pressed[i] && pressCyc[i] - onset < best) { best = pressCyc[i] - onset; winner = i; }
    interrupts();
    if (winner >= 0) { rtUs = cyc_to_us(best); break; }
    if (el >= timeout) break;
  }
  if (ledOn) digitalWrite(PIN_STIM, LOW);
  if (loopback) { busyWaitUs(30000); digitalWrite(PIN_LOOP, HIGH); }   // release after lockout
  armed = false;
  LINK.print("R,"); LINK.print(id); LINK.print(','); LINK.print(winner); LINK.print(',');
  LINK.print(rtUs); LINK.print(','); LINK.print(lateUs); LINK.print(','); LINK.println(earlyCount);
}

void handle(char *cmd) {
  if (!strcmp(cmd, "HELLO")) {
    LINK.print("H,"); LINK.print(FW); LINK.print(",cyc_per_us="); LINK.println(g_cyc_per_us, 3);
    return;
  }
  bool loop = !strncmp(cmd, "LOOP ", 5);
  if (!loop && strncmp(cmd, "TRIAL ", 6)) return;
  long v[4] = {0, 0, 0, 0}; int n = 0;
  for (char *p = strtok(cmd + (loop ? 5 : 6), ","); p && n < 4; p = strtok(nullptr, ",")) v[n++] = atol(p);
  if (loop && n == 3) runTrial(v[0], v[1], 0, 1000, true, v[2]);
  else if (!loop && n == 4) runTrial(v[0], v[1], v[2], v[3], false, 0);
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
  LINK.print("H,"); LINK.print(FW); LINK.print(",cyc_per_us="); LINK.println(g_cyc_per_us, 3);
}

void loop() {
  if (rx.poll(LINK)) handle(rx.buf);
}
