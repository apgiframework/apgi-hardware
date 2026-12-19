// apgi_one_over_f.ino - C3: multi-timescale 1/f noise demonstrator.
// K Ornstein-Uhlenbeck (leaky, noise-driven) processes with geometrically spaced
// time constants, updated exactly at 1 kHz, summed. Variance weights
// tau^(2*alpha - 2) give a 1/f^(2*alpha - 1) spectrum (DFA exponent alpha)
// between about 1/(2*pi*tau_max) and 1/(2*pi*tau_min).
//
// Output: A0 (DAC0) carries the sum as 0..3.3 V (optional; scope or RC filter).
// Link:   N,ms,x   x = mean of the ten 1 ms values in each 10 ms block (100 Hz)
// Commands: ALPHA:<0.5..1.5>  SEED:<n>  HELLO  (ALPHA/SEED restart the processes)

#include "apgi_time.h"

const char *FW = "apgi_one_over_f 1.0";
const int K = 5;
const float TAU[K] = {0.01f, 0.1f, 1.0f, 10.0f, 100.0f};   // seconds
const float DT = 0.001f;

float alphaTarget = 0.90f;
uint32_t seed = 12345;
float x[K], a[K], s[K];
uint32_t modelMs = 0, blockN = 0;
float blockSum = 0;
LineReader rx;

void configure() {
  float w[K], tot = 0;
  for (int l = 0; l < K; l++) { w[l] = powf(TAU[l], 2 * alphaTarget - 2); tot += w[l]; }
  rng_seed(seed);
  for (int l = 0; l < K; l++) {
    float var = w[l] / tot;                       // total variance of the sum = 1
    a[l] = expf(-DT / TAU[l]);
    s[l] = sqrtf(var * (1 - a[l] * a[l]));
    x[l] = sqrtf(var) * rng_gauss();              // start in the stationary distribution
  }
  blockN = 0; blockSum = 0;
  LINK.print("H,"); LINK.print(FW); LINK.print(",alpha="); LINK.print(alphaTarget, 3);
  LINK.print(",seed="); LINK.print(seed); LINK.print(",K="); LINK.print(K);
  LINK.print(",tau_min=0.01,tau_max=100"); LINK.println();
}

float step() {
  float sum = 0;
  for (int l = 0; l < K; l++) { x[l] = a[l] * x[l] + s[l] * rng_gauss(); sum += x[l]; }
  return sum;
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  analogWriteResolution(12);
  configure();
  modelMs = millis();
}

void loop() {
  if (rx.poll(LINK)) {
    if (!strncmp(rx.buf, "ALPHA:", 6)) { alphaTarget = constrain(atof(rx.buf + 6), 0.5f, 1.5f); configure(); }
    else if (!strncmp(rx.buf, "SEED:", 5)) { seed = strtoul(rx.buf + 5, nullptr, 10); configure(); }
    else if (!strcmp(rx.buf, "HELLO")) configure();
  }
  uint32_t now = millis();
  while ((int32_t)(now - modelMs) > 0) {
    modelMs++;
    float v = step();
    int code = (int)(2048 + 600 * v);             // +/- ~3.4 sd within 0..4095
    analogWrite(DAC0, code < 0 ? 0 : (code > 4095 ? 4095 : code));
    blockSum += v;
    if (++blockN == 10) {
      LINK.print("N,"); LINK.print(modelMs); LINK.print(','); LINK.println(blockSum / 10, 5);
      blockN = 0; blockSum = 0;
    }
  }
}
