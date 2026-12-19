// apgi_homeostat.ino - C5: allostatic thermal homeostat plant (no person involved).
// L293D drives the fan (channel 1) and a resistor heater (channel 2); a thermistor
// taped to the heater measures temperature. The controllers run on Linux.
//
// Wiring (L293D pin numbers):
//   16 VCC1 <- 5V        8 VCC2 <- 5V (or external 5 V supply, grounds joined)
//   4,5,12,13 -> GND
//   1 EN1 <- D9 (fan PWM)    2 IN1 <- D7    7 IN2 <- D4    3/6 OUT1/OUT2 -> motor
//   9 EN2 <- D10 (heater PWM) 10 IN3 <- D11  15 IN4 -> GND  11 OUT3 -> heater -> GND
//   Heater: two 330 ohm resistors in parallel. Thermistor taped to them:
//   3V3 -> 10 kohm -> A4 -> thermistor -> GND
//
// Safety in firmware: heater forced off above T_MAX, on a sensor fault, or when
// Linux sends nothing for 5 s.
//
// Telemetry 10 Hz: T,ms,adc,temp_c,fan,heat,fault   (fault: 0 ok, 1 over-temp, 2 sensor, 3 watchdog)
// Commands: FAN:<0-255>  HEAT:<0-255>  BETA:<B>  R0:<ohms at 25 C>  HELLO

#include "apgi_time.h"

const char *FW = "apgi_homeostat 1.0";
const int PIN_FAN_EN = D9, PIN_FAN_IN1 = D7, PIN_FAN_IN2 = D4;
const int PIN_HEAT_EN = D10, PIN_HEAT_IN3 = D11, PIN_THERM = A4;
const float R_FIXED = 10000.0f;      // divider resistor
const float T_MAX = 60.0f;           // degC, heater cut-off
const uint32_t WATCHDOG_MS = 5000;

float betaK = 3950.0f, r0 = 10000.0f;
int fan = 0, heat = 0, fault = 0;
uint32_t lastCmd = 0, lastTel = 0;
float tempC = 0; int adcRaw = 0;
LineReader rx;

float readTemp() {
  long sum = 0;
  for (int i = 0; i < 16; i++) sum += analogRead(PIN_THERM);
  adcRaw = sum / 16;
  if (adcRaw < 20 || adcRaw > 4075) return NAN;            // open or shorted sensor
  float r = R_FIXED * adcRaw / (4095.0f - adcRaw);
  float invT = 1.0f / 298.15f + logf(r / r0) / betaK;
  return 1.0f / invT - 273.15f;
}

void apply() {
  analogWrite(PIN_FAN_EN, fan);
  analogWrite(PIN_HEAT_EN, fault ? 0 : heat);
}

void hello() {
  LINK.print("H,"); LINK.print(FW); LINK.print(",beta="); LINK.print(betaK, 0);
  LINK.print(",r0="); LINK.print(r0, 0); LINK.print(",t_max="); LINK.print(T_MAX, 1);
  LINK.print(','); LINK.println(APGI_BUILD_INFO);
}

void setup() {
  LINK.begin(LINK_BAUD);
  analogReadResolution(12);
  pinMode(PIN_FAN_IN1, OUTPUT); pinMode(PIN_FAN_IN2, OUTPUT); pinMode(PIN_HEAT_IN3, OUTPUT);
  digitalWrite(PIN_FAN_IN1, HIGH); digitalWrite(PIN_FAN_IN2, LOW);    // fan one direction
  digitalWrite(PIN_HEAT_IN3, HIGH);                                     // OUT3 high when EN2 on
  pinMode(PIN_FAN_EN, OUTPUT); pinMode(PIN_HEAT_EN, OUTPUT);
  apply();
  hello();
}

void loop() {
  while (rx.poll(LINK)) {
    lastCmd = millis();
    if (!strncmp(rx.buf, "FAN:", 4)) fan = constrain(atoi(rx.buf + 4), 0, 255);
    else if (!strncmp(rx.buf, "HEAT:", 5)) heat = constrain(atoi(rx.buf + 5), 0, 255);
    else if (!strncmp(rx.buf, "BETA:", 5)) betaK = atof(rx.buf + 5);
    else if (!strncmp(rx.buf, "R0:", 3)) r0 = atof(rx.buf + 3);
    else if (!strcmp(rx.buf, "HELLO")) hello();
  }
  uint32_t now = millis();
  if (now - lastTel >= 100) {
    lastTel = now;
    tempC = readTemp();
    if (isnan(tempC)) fault = 2;
    else if (tempC > T_MAX) fault = 1;
    else if (now - lastCmd > WATCHDOG_MS) fault = 3;
    else fault = 0;
    if (fault == 3) fan = 0;
    apply();
    LINK.print("T,"); LINK.print(now); LINK.print(','); LINK.print(adcRaw); LINK.print(',');
    LINK.print(isnan(tempC) ? -999.0f : tempC, 2); LINK.print(','); LINK.print(fan); LINK.print(',');
    LINK.print(fault ? 0 : heat); LINK.print(','); LINK.println(fault);
  }
}
