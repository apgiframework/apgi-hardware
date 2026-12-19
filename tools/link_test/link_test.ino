// link_test.ino - is the MCU running, and which port/baud reaches Linux?
// Arduino UNO Q (arduino:zephyr). Flash it, then on the board run tools/link.sh take
// and watch /dev/ttyHS1 (see README in this folder).
//
// What it does, every 250 ms:
//   - blinks the green user LED (LED4) so you can SEE that the sketch runs;
//   - prints "LT,<port>,<baud>,<counter>,<ms>" on Serial2 (internal link to
//     /dev/ttyHS1) and on Serial1 (D0/D1 header pins);
//   - Serial2 switches baud every 6 s: 115200 -> 1000000 -> 115200 ...
//     so one of the two stty settings on Linux will show clean text;
//   - echoes back any line Linux sends as "ECHO,<text>".
// If the LED does not blink, the sketch is not running (the loader is still
// waiting for Linux: run "link.sh take", or build with Tools > Startup mode > Immediate).

#include <Arduino.h>

#ifdef ARDUINO_ROUTER_SERIAL
#define LINK ARDUINO_ROUTER_SERIAL      // = Serial2 = LPUART1 on current cores
#define LINK_NAME "ROUTER_SERIAL"
#else
#define LINK Serial1                    // very old cores
#define LINK_NAME "Serial1(old core)"
#endif

const unsigned long BAUDS[] = {115200, 1000000};
uint8_t baudIdx = 0;
uint32_t counter = 0, lastTick = 0, lastSwitch = 0;
bool led = false;
char rxBuf[64]; size_t rxLen = 0;

void setup() {
  pinMode(LED4_G, OUTPUT);
  LINK.begin(BAUDS[0]);
#ifdef ARDUINO_ROUTER_SERIAL
  Serial1.begin(115200);                // D0/D1, only useful with a USB-TTL adapter
#endif
  lastSwitch = millis();
}

void loop() {
  uint32_t now = millis();

  if (now - lastSwitch >= 6000) {       // alternate the link baud
    lastSwitch = now;
    baudIdx ^= 1;
    LINK.flush();
    LINK.end();
    LINK.begin(BAUDS[baudIdx]);
  }

  if (now - lastTick >= 250) {
    lastTick = now;
    led = !led;
    digitalWrite(LED4_G, led ? LOW : HIGH);
    counter++;
    LINK.print("LT," LINK_NAME ","); LINK.print(BAUDS[baudIdx]); LINK.print(',');
    LINK.print(counter); LINK.print(','); LINK.println(now);
#ifdef ARDUINO_ROUTER_SERIAL
    Serial1.print("LT,Serial1_D0D1,115200,"); Serial1.print(counter); Serial1.print(',');
    Serial1.println(now);
#endif
  }

  while (LINK.available() > 0) {
    char c = (char)LINK.read();
    if (c == '\r') continue;
    if (c == '\n') {
      rxBuf[rxLen] = 0;
      if (rxLen) { LINK.print("ECHO,"); LINK.println(rxBuf); }
      rxLen = 0;
    } else if (rxLen < sizeof(rxBuf) - 1) rxBuf[rxLen++] = c;
    else rxLen = 0;
  }
}
