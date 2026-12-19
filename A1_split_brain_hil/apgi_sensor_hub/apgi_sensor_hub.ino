// apgi_sensor_hub.ino - A1 sensor and model loop, and A5 precision array (HY-1).
// The MCU acquires and timestamps; the model runs only on Linux (common/apgi_adapter.py,
// pinned apgi_ref.core_step). Wiring cards: S-1 (A1) and HY-1 (A5), see the README.
// Protocol: common/frames.py. All logic lives in apgi_hub.h (shared with A3).

const char *FW = "apgi_sensor_hub 2.0";
const char *BUILD = "A1";
#define APGI_DISPLAY 0
#include "apgi_hub.h"

void setup() { hub_setup(); }
void loop() { hub_loop(); }
