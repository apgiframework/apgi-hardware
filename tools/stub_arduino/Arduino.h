// Minimal host-side stand-in for the Arduino API, used only by tools/stub_compile.sh to
// syntax-check the sketches with g++ when the real arduino:zephyr core is not available.
// It is NOT the UNO Q core: passing here says nothing about the real build (see CI).
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdio.h>
#include <stdlib.h>
#include <math.h>

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define CHANGE 1
#define FALLING 2
#define RISING 3
enum { LED3_R = 100, LED3_G, LED3_B, LED4_R, LED4_G, LED4_B };
enum { D0, D1, D2, D3, D4, D5, D6, D7, D8, D9, D10, D11, D12, D13, A0, A1, A2, A3, A4, A5, DAC0 = A0, DAC1 = A1 };
#define DEC 10
#define HEX 16

class Print {
 public:
  size_t write(uint8_t) { return 1; }
  size_t write(const uint8_t *, size_t n) { return n; }
  size_t write(const char *s) { return strlen(s); }
  size_t write(const char *, size_t n) { return n; }
  template <typename T> size_t print(T) { return 0; }
  template <typename T> size_t print(T, int) { return 0; }
  template <typename T> size_t println(T) { return 0; }
  template <typename T> size_t println(T, int) { return 0; }
  size_t println() { return 0; }
};
class Stream : public Print {
 public:
  int available() { return 0; }
  int read() { return -1; }
  void flush() {}
};
class HardwareSerial : public Stream {
 public:
  void begin(unsigned long) {}
  void end() {}
  operator bool() { return true; }
};
extern HardwareSerial Serial, Serial1, Serial2;
#define ARDUINO_ROUTER_SERIAL Serial2

unsigned long millis();
unsigned long micros();
void delay(unsigned long);
void delayMicroseconds(unsigned int);
void pinMode(int, int);
void digitalWrite(int, int);
int digitalRead(int);
int analogRead(int);
void analogWrite(int, int);
void analogReadResolution(int);
void analogWriteResolution(int);
int digitalPinToInterrupt(int);
void attachInterrupt(int, void (*)(), int);
void detachInterrupt(int);
void noInterrupts();
void interrupts();
long random(long);
long random(long, long);
#define constrain(x, lo, hi) ((x) < (lo) ? (lo) : ((x) > (hi) ? (hi) : (x)))
