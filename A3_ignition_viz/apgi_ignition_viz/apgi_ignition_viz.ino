// apgi_ignition_viz.ino - A3 lean ignition display.
// A3 is a display of A1's logged state, not a second model: this sketch is the A1
// acquisition firmware (apgi_hub.h) built with the 8 x 13 matrix renderer. The
// Linux host (A1_split_brain_hil/a1_host.py live --display) sends snapshots of the
// signed margin S - theta_eff on the display channel (X: lines, host -> MCU only)
// at 10-20 Hz, and EV:<n> for each model event; the MCU flashes D6 and reports the
// measured LED edge (E lines) to the event log.
//
// Outputs: on-board matrix (rows 0-3: S above theta_eff, rows 4-7: below; 13 columns of
// history) and one red LED on D6 through 330 ohm. The LCD, servo, buzzer and
// seven-segment outputs of version 1 are removed (off by default per the master plan);
// the servo busy-wait that blocked the loop is gone. Keep D6 out of the photoresistor's view.

const char *FW = "apgi_ignition_viz 2.0";
const char *BUILD = "A3";
#define APGI_DISPLAY 1
#include "apgi_hub.h"

void setup() { hub_setup(); }
void loop() { hub_loop(); }
