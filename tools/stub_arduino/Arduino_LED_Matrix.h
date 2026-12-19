// Stand-in for the UNO Q LED matrix library (syntax check only; see Arduino.h here).
#pragma once
#include <stdint.h>
class Arduino_LED_Matrix {
 public:
  void begin() {}
  void clear() {}
  void loadPixels(const uint8_t *, uint32_t) {}
};
