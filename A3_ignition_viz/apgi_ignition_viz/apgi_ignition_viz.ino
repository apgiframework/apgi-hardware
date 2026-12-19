// apgi_ignition_viz.ino - A3: APGI ignition and refractory visualisation, standalone.
// Runs a discrete APGI loop on the STM32U585 itself (1 ms steps); Linux is optional
// and only logs the "V," lines. All I/O at 3.3 V.
//
// Inputs:  A2 photoresistor (exteroceptive), D2 touch module (interoceptive),
//          A3 potentiometer = theta_0 (0.30 .. 0.90)
// Outputs: D6 red LED = ignition flash, D9 yellow LED = S_t (PWM), D10 green LED = touch,
//          D8 passive buzzer click, D13 servo tick, 8x13 matrix = theta_t history,
//          LCD1602 (I2C backpack on Wire2: SDA=A4, SCL=A5) = numbers,
//          1-digit 7-segment via 74HC595 (DS=D7, SHCP=D4, STCP=D12) = seconds since ignition.
//
// Log line to Linux (50 Hz): V,ms,light,dial,touch,s_inst,S,theta,theta0,ign_total
//
// The APGI update below is the same reference stand-in as common/apgi_core.py.
// Replace the four marked lines with your own equations.

#include "apgi_time.h"
#include "lcd_i2c.h"
#include "Arduino_LED_Matrix.h"

// ---- feature switches (set to 0 for parts you have not wired) ----
#define USE_LCD     1
#define USE_SERVO   1
#define USE_BUZZER  1
#define USE_SEVSEG  1

const char *FW = "apgi_ignition_viz 1.0";
const int PIN_LIGHT = A2, PIN_DIAL = A3, PIN_TOUCH = D2;
const int PIN_IGN = D6, PIN_SURP = D9, PIN_TOUCH_LED = D10, PIN_BUZZ = D8, PIN_SERVO = D13;
const int PIN_595_DS = D7, PIN_595_SH = D4, PIN_595_ST = D12;

// ---- APGI parameters (stand-in values; same as apgi_core.py) ----
const float TAU_S = 0.30f, SIGMA_S = 0.05f;
const float TAU_THETA = 12.0f, SIGMA_THETA = 0.01f, DELTA_RESET = 0.15f;
const float T_REF = 0.25f, LAMBDA_MAX = 20.0f, TEMP = 0.05f;
const float NORM_ALPHA = 0.01f, VAR_FLOOR = 0.01f, S_SCALE = 0.25f, PI_E = 1.0f, PI_I = 1.0f;
const uint32_t SEED = 12345;

Arduino_LED_Matrix matrix;
#if USE_LCD
LcdI2C<decltype(Wire2)> lcd(Wire2);
#endif

float S = 0, theta = 0.55f, theta0 = 0.55f, sInst = 0;
float light = 0, prevLight = -1, dial = 0.5f; int touch = 0;
float muE = 0, varE = 1, muI = 0, varI = 1; uint32_t nNorm = 0;
uint32_t modelMs = 0, lastSensor = 0, lastLog = 0, lastLcd = 0, lastMatrix = 0, lastServo = 0;
uint32_t lastIgnMs = 0, ignTotal = 0, ignUntil = 0, servoUntil = 0;
bool servoUp = false;
uint8_t history[13] = {0};

const uint8_t SEG[10] = {0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F}; // gfedcba

float zscore(float x, float &mu, float &var) {
  float a = NORM_ALPHA > 1.0f / nNorm ? NORM_ALPHA : 1.0f / nNorm;
  float d = x - mu; mu += a * d; var = (1 - a) * (var + a * d * d);
  return (x - mu) / sqrtf(var > VAR_FLOOR ? var : VAR_FLOOR);
}

void readSensors() {
  light = analogRead(PIN_LIGHT) / 4095.0f;
  dial = analogRead(PIN_DIAL) / 4095.0f;
  touch = digitalRead(PIN_TOUCH);
  theta0 = 0.30f + 0.60f * dial;
  float dx = prevLight < 0 ? 0 : fabsf(light - prevLight); prevLight = light;
  nNorm++;
  float ze = zscore(dx, muE, varE);
  float zi = zscore((float)touch, muI, varI);
  sInst = S_SCALE * (PI_E * (ze > 0 ? ze : 0) + PI_I * fabsf(zi));     // <- your S_inst
}

void ignite(uint32_t now) {
  theta += DELTA_RESET;                                                // <- your reset
  lastIgnMs = now; ignTotal++; ignUntil = now + 120;
#if USE_BUZZER
  tone(PIN_BUZZ, 2000, 25);
#endif
#if USE_SERVO
  servoUp = !servoUp; servoUntil = now + 400;
#endif
}

void apgiStep1ms(uint32_t now) {
  const float dt = 0.001f, sq = 0.0316228f;
  S += dt * (sInst - S) / TAU_S + SIGMA_S * sq * rng_gauss();                     // <- your dS
  theta += dt * (theta0 - theta) / TAU_THETA + SIGMA_THETA * sq * rng_gauss();   // <- your dtheta
  if (now - lastIgnMs >= (uint32_t)(T_REF * 1000) || ignTotal == 0) {
    float x = (S - theta) / TEMP; x = x > 50 ? 50 : (x < -50 ? -50 : x);
    float lambda = LAMBDA_MAX / (1.0f + expf(-x));                               // <- your hazard
    if (rng_u01() < 1.0f - expf(-lambda * dt)) ignite(now);
  }
}

// Writes v with 2 decimals into out (e.g. "-0.37"), without float printf.
void fix2(char *out, float v) {
  long h = lroundf(v * 100.0f); bool neg = h < 0; if (neg) h = -h;
  snprintf(out, 8, "%s%ld.%02ld", neg ? "-" : "", h / 100, h % 100);
}

void shiftDigit(uint8_t pattern) {
  digitalWrite(PIN_595_ST, LOW);
  shiftOut(PIN_595_DS, PIN_595_SH, MSBFIRST, pattern);
  digitalWrite(PIN_595_ST, HIGH);
}

void drawMatrix() {
  // history[] holds theta levels 0..7 per column (newest on the right); S is a dot in column 12
  uint8_t frame[8][13] = {{0}};
  for (int c = 0; c < 13; c++)
    for (int r = 0; r <= history[c] && r < 8; r++) frame[7 - r][c] = 1;
  int sRow = (int)(S * 8); sRow = sRow < 0 ? 0 : (sRow > 7 ? 7 : sRow);
  frame[7 - sRow][12] = (millis() / 100) % 2;                          // blinking S marker
  matrix.loadPixels(&frame[0][0], 104);
}

void servoService(uint32_t now) {
#if USE_SERVO
  if ((int32_t)(servoUntil - now) <= 0 || now - lastServo < 20) return;
  lastServo = now;
  uint32_t widthUs = servoUp ? 1700 : 1300;                            // ~ +/- 20 degrees
  digitalWrite(PIN_SERVO, HIGH);
  uint32_t c0 = cyc_now(); while (cyc_to_us(cyc_now() - c0) < widthUs) {}
  digitalWrite(PIN_SERVO, LOW);
#endif
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  rng_seed(SEED);
  analogReadResolution(12);
  pinMode(PIN_TOUCH, INPUT);
  pinMode(PIN_IGN, OUTPUT); pinMode(PIN_SURP, OUTPUT); pinMode(PIN_TOUCH_LED, OUTPUT);
  pinMode(PIN_SERVO, OUTPUT); digitalWrite(PIN_SERVO, LOW);
  pinMode(PIN_595_DS, OUTPUT); pinMode(PIN_595_SH, OUTPUT); pinMode(PIN_595_ST, OUTPUT);
  matrix.begin(); matrix.clear();
#if USE_LCD
  uint8_t a = lcd.begin();
  if (a) { lcd.setCursor(0, 0); lcd.print("APGI ignition"); }
  LINK.print("H,"); LINK.print(FW); LINK.print(",lcd_addr=0x"); LINK.print(a, HEX);
#else
  LINK.print("H,"); LINK.print(FW);
#endif
  LINK.print(",seed="); LINK.print(SEED); LINK.print(",cyc_per_us="); LINK.println(g_cyc_per_us, 2);
  readSensors(); theta = theta0;
  modelMs = millis();
}

void loop() {
  uint32_t now = millis();
  if (now - lastSensor >= 20) { lastSensor = now; readSensors(); }
  while ((int32_t)(now - modelMs) > 0) { modelMs++; apgiStep1ms(modelMs); }   // catch up in 1 ms steps

  digitalWrite(PIN_IGN, (int32_t)(ignUntil - now) > 0 ? HIGH : LOW);
  float sClip = S < 0 ? 0 : (S > 1 ? 1 : S);
  analogWrite(PIN_SURP, (int)(sClip * 255));
  digitalWrite(PIN_TOUCH_LED, touch);
  servoService(now);

  if (now - lastMatrix >= 500) {                                     // one column per 0.5 s
    lastMatrix = now;
    for (int c = 0; c < 12; c++) history[c] = history[c + 1];
    int lvl = (int)((theta - 0.2f) / 1.0f * 8); history[12] = lvl < 0 ? 0 : (lvl > 7 ? 7 : lvl);
    drawMatrix();
#if USE_SEVSEG
    uint32_t secs = ignTotal ? (now - lastIgnMs) / 1000 : 9;
    shiftDigit(SEG[secs > 9 ? 9 : secs]);
#endif
  }
#if USE_LCD
  if (now - lastLcd >= 250 && lcd.ok()) {
    lastLcd = now;
    char l1[17], l2[17], a[8], b[8], c[8];      // integer formatting: no float printf needed
    fix2(a, S); fix2(b, theta); fix2(c, theta0);
    snprintf(l1, sizeof l1, "S%6s th%6s", a, b);
    snprintf(l2, sizeof l2, "th0%5s ign%4lu", c, (unsigned long)(ignTotal % 10000));
    lcd.setCursor(0, 0); lcd.print(l1); lcd.setCursor(0, 1); lcd.print(l2);
  }
#endif
  if (now - lastLog >= 20) {
    lastLog = now;
    LINK.print("V,"); LINK.print(now); LINK.print(','); LINK.print(light, 4); LINK.print(',');
    LINK.print(dial, 4); LINK.print(','); LINK.print(touch); LINK.print(','); LINK.print(sInst, 4);
    LINK.print(','); LINK.print(S, 4); LINK.print(','); LINK.print(theta, 4); LINK.print(',');
    LINK.print(theta0, 4); LINK.print(','); LINK.println(ignTotal);
  }
}
