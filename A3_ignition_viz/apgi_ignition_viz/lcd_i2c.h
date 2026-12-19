// lcd_i2c.h - minimal HD44780 LCD1602 driver for a PCF8574 I2C backpack.
// Written for the UNO Q so it can use any Wire instance (Wire2 = A4/A5).
// Backpack wiring assumed (standard): P0=RS P1=RW P2=E P3=backlight P4..P7=D4..D7.
#pragma once
#include <Arduino.h>
#include <Wire.h>

template <typename W>
class LcdI2C {
 public:
  explicit LcdI2C(W &wire) : w_(wire) {}

  // Probes 0x27 then 0x3F. Returns the address found, or 0 if none.
  uint8_t begin() {
    w_.begin();
    const uint8_t cands[] = {0x27, 0x3F};
    for (uint8_t a : cands) {
      w_.beginTransmission(a);
      if (w_.endTransmission() == 0) { addr_ = a; break; }
    }
    if (!addr_) return 0;
    delay(50);
    write4(0x30); delay(5); write4(0x30); delayMicroseconds(150); write4(0x30);
    write4(0x20);                 // 4-bit mode
    cmd(0x28);                    // 2 lines, 5x8
    cmd(0x0C);                    // display on, cursor off
    cmd(0x06);                    // entry mode
    clear();
    return addr_;
  }
  void clear() { cmd(0x01); delay(2); }
  void setCursor(uint8_t col, uint8_t row) { cmd(0x80 | (col + (row ? 0x40 : 0))); }
  void print(const char *s) { while (*s) data((uint8_t)*s++); }
  bool ok() const { return addr_ != 0; }

 private:
  W &w_;
  uint8_t addr_ = 0;
  static const uint8_t BL = 0x08, EN = 0x04, RS = 0x01;
  void expander(uint8_t v) { w_.beginTransmission(addr_); w_.write(v | BL); w_.endTransmission(); }
  void pulse(uint8_t v) { expander(v | EN); delayMicroseconds(1); expander(v & ~EN); delayMicroseconds(40); }
  void write4(uint8_t v) { expander(v); pulse(v); }
  void send(uint8_t v, uint8_t mode) { write4((v & 0xF0) | mode); write4(((v << 4) & 0xF0) | mode); }
  void cmd(uint8_t v) { send(v, 0); }
  void data(uint8_t v) { send(v, RS); }
};
