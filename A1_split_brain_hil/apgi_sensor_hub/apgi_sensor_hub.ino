// apgi_sensor_hub.ino - MCU firmware for apps A1 (split-brain HIL) and A5
// (multichannel precision array). Arduino UNO Q, STM32U585, all I/O at 3.3 V.
//
// Streams one line per sample to Linux over the internal UART:
//   D,ms,light,dial,touch,therm,ir,vib,dist_mm
//     light, dial, therm, ir : 0..1 (12-bit ADC / 4095)
//     touch                  : 0/1
//     vib                    : vibration-sensor edges counted since last sample
//     dist_mm                : last HC-SR04 distance, -1 if no echo
// Accepts commands (one per line):
//   IGN          flash the ignition LED (D6) for 120 ms
//   SURP:<0-255> surprise LED (D9) brightness
//   TOUCH:<0|1>  touch LED (D10)
//   RATE:<ms>    sample period, 5..1000 ms (default 10 ms = 100 Hz)
//   PING         reply "P,<ms>"
//
// Pin map (see the app guide for wiring):
//   A2 photoresistor   A3 potentiometer   A4 thermistor   A1 flame sensor AO
//   D2 touch module    D12 vibration DO   D7 HC-SR04 Trig D4 HC-SR04 Echo (via divider)
//   D6 ignition LED    D9 surprise LED    D10 touch LED

#include "apgi_time.h"

const char *FW = "apgi_sensor_hub 1.0";

const int PIN_LIGHT = A2, PIN_DIAL = A3, PIN_THERM = A4, PIN_IR = A1;
const int PIN_TOUCH = D2, PIN_VIB = D12, PIN_TRIG = D7, PIN_ECHO = D4;
const int PIN_IGN_LED = D6, PIN_SURP_LED = D9, PIN_TOUCH_LED = D10;

const uint32_t PING_PERIOD_MS = 60;     // HC-SR04 needs >= 60 ms between pings
const uint32_t ECHO_TIMEOUT_US = 30000; // ~5 m round trip

uint32_t samplePeriodMs = 10;
uint32_t lastSample = 0, lastPing = 0, ignUntil = 0;

volatile uint32_t vibCount = 0;
volatile uint32_t echoRiseCyc = 0, echoWidthCyc = 0;
volatile bool echoRising = false, echoDone = false;
uint32_t pingSentCyc = 0; // DWT cycles at the trigger pulse
bool pingPending = false;
int32_t distMm = -1;

LineReader rx;

void sayHello();

void onVib() { vibCount++; }

void onEcho() {
  uint32_t c = cyc_now();
  if (digitalRead(PIN_ECHO)) { echoRiseCyc = c; echoRising = true; }
  else if (echoRising) { echoWidthCyc = c - echoRiseCyc; echoRising = false; echoDone = true; }
}

float readNorm(int pin) { return analogRead(pin) / 4095.0f; }

void handle(const char *cmd) {
  if (!strcmp(cmd, "IGN")) ignUntil = millis() + 120;
  else if (!strncmp(cmd, "SURP:", 5)) analogWrite(PIN_SURP_LED, constrain(atoi(cmd + 5), 0, 255));
  else if (!strncmp(cmd, "TOUCH:", 6)) digitalWrite(PIN_TOUCH_LED, atoi(cmd + 6) ? HIGH : LOW);
  else if (!strncmp(cmd, "RATE:", 5)) samplePeriodMs = constrain(atoi(cmd + 5), 5, 1000);
  else if (!strcmp(cmd, "PING")) { LINK.print("P,"); LINK.println(millis()); }
  else if (!strcmp(cmd, "HELLO")) sayHello();
}

void sayHello() {
  LINK.print("H,"); LINK.print(FW); LINK.print(",period_ms="); LINK.print(samplePeriodMs);
  LINK.print(",cyc_per_us="); LINK.println(g_cyc_per_us, 2);
}

void servicePing(uint32_t nowMs) {
  if (echoDone) {
    noInterrupts(); uint32_t w = echoWidthCyc; echoDone = false; interrupts();
    distMm = (int32_t)(cyc_to_us(w) * 0.1715f);   // 343 m/s, round trip / 2
    pingPending = false;
  }
  if (pingPending && cyc_to_us(cyc_now() - pingSentCyc) > ECHO_TIMEOUT_US + 1000) {
    distMm = -1; pingPending = false;              // no echo
  }
  if (!pingPending && nowMs - lastPing >= PING_PERIOD_MS) {
    lastPing = nowMs;
    digitalWrite(PIN_TRIG, HIGH);
    uint32_t c0 = cyc_now(); while (cyc_to_us(cyc_now() - c0) < 10) {}
    digitalWrite(PIN_TRIG, LOW);
    pingSentCyc = cyc_now();
    pingPending = true;
  }
}

void setup() {
  LINK.begin(LINK_BAUD);
  cyc_init();
  analogReadResolution(12);
  pinMode(PIN_TOUCH, INPUT);
  pinMode(PIN_VIB, INPUT);
  pinMode(PIN_ECHO, INPUT);
  pinMode(PIN_TRIG, OUTPUT); digitalWrite(PIN_TRIG, LOW);
  pinMode(PIN_IGN_LED, OUTPUT); pinMode(PIN_SURP_LED, OUTPUT); pinMode(PIN_TOUCH_LED, OUTPUT);
  digitalWrite(PIN_IGN_LED, LOW); analogWrite(PIN_SURP_LED, 0); digitalWrite(PIN_TOUCH_LED, LOW);
  attachInterrupt(digitalPinToInterrupt(PIN_VIB), onVib, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_ECHO), onEcho, CHANGE);
  sayHello();
}

void loop() {
  while (rx.poll(LINK)) handle(rx.buf);
  uint32_t now = millis();
  digitalWrite(PIN_IGN_LED, (int32_t)(ignUntil - now) > 0 ? HIGH : LOW);
  servicePing(now);

  if (now - lastSample >= samplePeriodMs) {
    lastSample += samplePeriodMs;
    if (now - lastSample > samplePeriodMs) lastSample = now;   // fell behind: resync
    noInterrupts(); uint32_t vib = vibCount; vibCount = 0; interrupts();
    LINK.print("D,");   LINK.print(now);
    LINK.print(',');    LINK.print(readNorm(PIN_LIGHT), 4);
    LINK.print(',');    LINK.print(readNorm(PIN_DIAL), 4);
    LINK.print(',');    LINK.print(digitalRead(PIN_TOUCH));
    LINK.print(',');    LINK.print(readNorm(PIN_THERM), 4);
    LINK.print(',');    LINK.print(readNorm(PIN_IR), 4);
    LINK.print(',');    LINK.print(vib);
    LINK.print(',');    LINK.println(distMm);
  }
}
