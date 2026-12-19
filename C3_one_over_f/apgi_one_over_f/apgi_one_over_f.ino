// apgi_one_over_f.ino - C3 spectral control, version 2 (master plan section C3).
// K Ornstein-Uhlenbeck (leaky, noise-driven) processes with geometrically spaced time
// constants, updated exactly at 1 kHz and summed. Variance weights tau^(2*alpha - 2) give a
// 1/f^(2*alpha - 1) spectrum between about 1/(2*pi*tau_max) and 1/(2*pi*tau_min).
// The weights encode the target exponent: this is a POSITIVE CONTROL for the analysis,
// not evidence for APGI.
//
// Version 2: HELLO is read-only (it no longer restarts the generator). The generator is
// configured by ALPHA/SEED only while stopped and (re)starts only on START, after the host
// has logged HELLO. Each line carries a sequence number so the host can see gaps.
//
// Output: A0 (DAC0) carries the sum as 0..3.3 V (optional; scope or RC filter).
// Link:   N,seq,ms,x   x = mean of the ten 1 ms values in each 10 ms block (100 Hz)
// Commands: HELLO | START | STOP | ALPHA:<0.5..1.5> | SEED:<n>    (ALPHA/SEED refused while running)

#include "apgi_time.h"

const char *FW = "apgi_one_over_f 2.0";
const int K = 5;
const float TAU[K] = {0.01f, 0.1f, 1.0f, 10.0f, 100.0f};   // seconds
const float DT = 0.001f;

float alphaTarget = 0.90f;
uint32_t seed = 12345;
float x[K], a[K], s[K];
uint32_t modelMs = 0, blockN = 0, seq = 0;
float blockSum = 0;
bool running = false;
LineReader rx;

void configure() {                                 // called by START only
  float w[K], tot = 0;
  for (int l = 0; l < K; l++) { w[l] = powf(TAU[l], 2 * alphaTarget - 2); tot += w[l]; }
  rng_seed(seed);
  for (int l = 0; l < K; l++) {
    float var = w[l] / tot;                       // total variance of the sum = 1
    a[l] = expf(-DT / TAU[l]);
    s[l] = sqrtf(var * (1 - a[l] * a[l]));
    x[l] = sqrtf(var) * rng_gauss();              // start in the stationary distribution
  }
  blockN = 0; blockSum = 0; seq = 0;
}

void hello() {                                     // metadata only
  LINK.print("H,fw="); LINK.print(FW); LINK.print(",alpha="); LINK.print(alphaTarget, 3);
  LINK.print(",seed="); LINK.print(seed); LINK.print(",K="); LINK.print(K);
  LINK.print(",tau_min=0.01,tau_max=100,block_ms=10,running="); LINK.print(running ? 1 : 0);
  LINK.print(','); LINK.println(APGI_BUILD_INFO);
}

void ack(const char *c, const char *r) { LINK.print("A,"); LINK.print(c); LINK.print(','); LINK.println(r); }

float step() {
  float sum = 0;
  for (int l = 0; l < K; l++) { x[l] = a[l] * x[l] + s[l] * rng_gauss(); sum += x[l]; }
  return sum;
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  analogWriteResolution(12);
  analogWrite(DAC0, 2048);
  hello();
}

void loop() {
  if (rx.poll(LINK)) {
    if (!strcmp(rx.buf, "HELLO")) hello();
    else if (!strcmp(rx.buf, "START")) { configure(); modelMs = millis(); running = true; ack("START", "ok"); }
    else if (!strcmp(rx.buf, "STOP")) { running = false; analogWrite(DAC0, 2048); ack("STOP", "ok"); }
    else if (running) ack(rx.buf, "err,running");
    else if (!strncmp(rx.buf, "ALPHA:", 6)) { alphaTarget = constrain(atof(rx.buf + 6), 0.5f, 1.5f); ack("ALPHA", "ok"); }
    else if (!strncmp(rx.buf, "SEED:", 5)) { seed = strtoul(rx.buf + 5, nullptr, 10); ack("SEED", "ok"); }
  }
  if (!running) return;
  uint32_t now = millis();
  while ((int32_t)(now - modelMs) > 0) {
    modelMs++;
    float v = step();
    int code = (int)(2048 + 600 * v);             // +/- ~3.4 sd within 0..4095
    analogWrite(DAC0, code < 0 ? 0 : (code > 4095 ? 4095 : code));
    blockSum += v;
    if (++blockN == 10) {
      LINK.print("N,"); LINK.print(seq++); LINK.print(','); LINK.print(modelMs); LINK.print(',');
      LINK.println(blockSum / 10, 6);
      blockN = 0; blockSum = 0;
    }
  }
}
