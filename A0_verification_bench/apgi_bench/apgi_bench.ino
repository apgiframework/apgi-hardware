// apgi_bench.ino - A0 verification bench: the UNO Q tests APGI against itself.
// The STM32U585 plays seeded test sequences on its two 12-bit DACs and reads
// them back through two ADC inputs, one sample per period, timestamped in us.
//
// Wiring (disconnect every other circuit first):
//   A0 (DAC0) --[1 kOhm]-- A2      exteroceptive channel x_e
//   A1 (DAC1) --[1 kOhm]-- A3      interoceptive channel x_i
//   (three 330 Ohm in series = 990 Ohm also works)
//
// Protocol on the internal UART (/dev/ttyHS1 on Linux), one line each:
//   Linux -> MCU
//     HELLO                         reply H,<fw>,...
//     PLAN,<seed>                   clear the plan, set the 32-bit seed
//     SEG,n,period_us,jitter_us,flags,drop_every,drop_len,
//         k0,a0,b0,c0,d0,e0,f0,k1,a1,b1,c1,d1,e1,f1     (one line, 20 ints)
//                                   append a segment (see bench_gen.h); reply A,<index>
//     GO                            play the plan; reply G,<total samples>
//     ABORT                         stop playing
//   MCU -> Linux
//     S,k,t_us,dac0,dac1,adc2,adc3  one per sample that is not deliberately dropped
//     E,total,sent,dropped,overruns end of the plan
//     X,<reason>                    error (bad command, plan full, ...)
// Sample k: write both DACs, wait SETTLE_US, read A2 then A3, timestamp, send.
// Flags: bit0 / bit1 freeze the reported A2 / A3 value at its first reading in
// the segment ("frozen sensor"). drop_every/drop_len: the last drop_len samples
// of every drop_every are generated and measured but not sent ("missing samples").

#include "apgi_time.h"
#include "bench_gen.h"

const char *FW = "apgi_bench 1.0";
const int PIN_X_E = A2, PIN_X_I = A3;
const uint32_t SETTLE_US = 50;
const uint32_t MIN_PERIOD_US = 4000;   // a 42-byte line needs 3.6 ms at 115200 baud

SegSpec plan[BENCH_MAX_SEG];
int nSeg = 0;
uint32_t planSeed = 1;

bool playing = false;
int seg = 0;
uint32_t k = 0, sent = 0, dropped = 0, overruns = 0, total = 0;
uint32_t nextUs = 0, segPeriod = 0;
ChanGen gen[2];
XorShift32 trng;
int frozen[2] = {0, 0};

struct BigLineReader {
  char buf[200]; size_t len = 0;
  bool poll(Stream &io) {
    while (io.available() > 0) {
      char c = (char)io.read();
      if (c == '\r') continue;
      if (c == '\n') { buf[len] = 0; bool ok = len > 0; len = 0; if (ok) return true; continue; }
      if (len < sizeof(buf) - 1) buf[len++] = c; else len = 0;
    }
    return false;
  }
} rx;

static bool parseInts(const char *s, int32_t *out, int n) {
  for (int i = 0; i < n; i++) {
    char *end;
    out[i] = (int32_t)strtol(s, &end, 10);
    if (end == s) return false;
    s = end;
    if (i < n - 1) { if (*s != ',') return false; s++; }
  }
  return *s == 0;
}

void sayHello() {
  LINK.print("H,"); LINK.print(FW);
  LINK.print(",dac_bits=12,adc_bits=12,settle_us="); LINK.print(SETTLE_US);
  LINK.print(",max_seg="); LINK.print(BENCH_MAX_SEG);
  LINK.print(",cyc_per_us="); LINK.print(g_cyc_per_us, 2);
  LINK.print(','); LINK.println(APGI_BUILD_INFO);
}

void beginSegment() {
  for (int c = 0; c < 2; c++) gen[c].begin(plan[seg].ch[c]);
  frozen[0] = frozen[1] = -1;
}

void startPlan() {
  total = 0;
  for (int i = 0; i < nSeg; i++) total += plan[i].n;
  for (int c = 0; c < 2; c++) gen[c].rng.seed(chan_seed(planSeed, c));
  trng.seed(timing_seed(planSeed));
  seg = 0; k = 0; sent = 0; dropped = 0; overruns = 0;
  LINK.print("G,"); LINK.println(total);
  if (!nSeg || !total) { LINK.println("E,0,0,0,0"); return; }
  beginSegment();
  segPeriod = seg_period(plan[seg], trng);
  nextUs = micros() + 20000;           // first sample 20 ms after GO
  playing = true;
}

void finishPlan() {
  playing = false;
  analogWrite(DAC0, 2048); analogWrite(DAC1, 2048);
  LINK.print("E,"); LINK.print(total); LINK.print(','); LINK.print(sent);
  LINK.print(','); LINK.print(dropped); LINK.print(','); LINK.println(overruns);
}

void handle(const char *cmd) {
  if (!strcmp(cmd, "HELLO")) sayHello();
  else if (!strncmp(cmd, "PLAN,", 5)) { planSeed = strtoul(cmd + 5, nullptr, 10); nSeg = 0; playing = false; LINK.println("A,-1"); }
  else if (!strncmp(cmd, "SEG,", 4)) {
    int32_t v[20];
    if (playing) { LINK.println("X,busy"); return; }
    if (nSeg >= BENCH_MAX_SEG) { LINK.println("X,plan_full"); return; }
    if (!parseInts(cmd + 4, v, 20)) { LINK.println("X,bad_seg"); return; }
    SegSpec &s = plan[nSeg];
    s.n = v[0]; s.period_us = v[1]; s.jitter_us = v[2]; s.flags = v[3]; s.drop_every = v[4]; s.drop_len = v[5];
    if (s.period_us < MIN_PERIOD_US + s.jitter_us || s.drop_len > s.drop_every) { LINK.println("X,bad_timing"); return; }
    for (int c = 0; c < 2; c++) {
      ChanSpec &ch = s.ch[c]; const int32_t *p = v + 6 + 7 * c;
      ch.kind = p[0]; ch.a = p[1]; ch.b = p[2]; ch.c = p[3]; ch.d = p[4]; ch.e = p[5]; ch.f = p[6];
    }
    LINK.print("A,"); LINK.println(nSeg++);
  }
  else if (!strcmp(cmd, "GO")) { if (!playing) startPlan(); }
  else if (!strcmp(cmd, "ABORT")) { if (playing) finishPlan(); }
  else { LINK.print("X,unknown:"); LINK.println(cmd); }
}

void playOne() {
  const SegSpec &s = plan[seg];
  uint32_t j = gen[0].j;                 // index inside the segment (same for both channels)
  int32_t d0 = gen[0].next(s.ch[0]);
  int32_t d1 = gen[1].next(s.ch[1]);
  analogWrite(DAC0, d0);
  analogWrite(DAC1, d1);
  delayMicroseconds(SETTLE_US);
  int a0 = analogRead(PIN_X_E);
  int a1 = analogRead(PIN_X_I);
  uint32_t t = micros();
  if (s.flags & F_FREEZE0) { if (frozen[0] < 0) frozen[0] = a0; a0 = frozen[0]; }
  if (s.flags & F_FREEZE1) { if (frozen[1] < 0) frozen[1] = a1; a1 = frozen[1]; }
  if (seg_drops(s, j)) dropped++;
  else {
    LINK.print("S,"); LINK.print(k); LINK.print(','); LINK.print(t);
    LINK.print(','); LINK.print(d0); LINK.print(','); LINK.print(d1);
    LINK.print(','); LINK.print(a0); LINK.print(','); LINK.println(a1);
    sent++;
  }
  k++;
  if (gen[0].j >= s.n) {
    if (++seg >= nSeg) { finishPlan(); return; }
    beginSegment();
  }
  segPeriod = seg_period(plan[seg], trng);
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  analogWriteResolution(12);
  analogReadResolution(12);
  analogWrite(DAC0, 2048); analogWrite(DAC1, 2048);
  sayHello();
}

void loop() {
  while (rx.poll(LINK)) handle(rx.buf);
  if (!playing) return;
  uint32_t now = micros();
  if ((int32_t)(now - nextUs) >= 0) {
    if ((int32_t)(now - nextUs) > (int32_t)segPeriod) { overruns++; nextUs = now; }   // fell a whole period behind
    playOne();
    nextUs += segPeriod;
  }
}
