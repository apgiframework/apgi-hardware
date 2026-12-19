# C5 · Thermal control (not rebuilt)

**Excluded from APGI results.** C5 still runs the labelled stand-in model
(`common/demo_standin.py`, "not APGI v1.2"), not the pinned SSOT reference. Every C5 log
header says `apgi_results=excluded ...` and `reference=none (demo_standin.py)`, and no C5
number may be quoted as an APGI result.

**Do not power the heater yet.** The master plan lists C5's watchdog and fault logic as
unsafe: faults must latch and heat must be timed before the heater circuit is connected.
Until then, run C5 only against the simulator:

```sh
python3 tools/sim_mcu.py homeostat          # prints a pseudo-terminal path
python3 C5_thermal_homeostat/c5_host.py step --port <path> --minutes 1
```

To bring C5 into the APGI results it needs: latched faults and timed heat in the sketch,
then the host moved onto `common/apgi_adapter.py` with a manifest, like A1.
