#!/bin/sh
# link.sh take|give|status|recover
#   take   : free the internal UART (/dev/ttyHS1) for the APGI apps (raw-UART mode)
#   give   : hand it back to arduino-router, restoring the router state saved by take
#   status : who owns the UART, the start-gate line, and any saved take state
#   recover: give back unconditionally (after a crash, a reboot or a lost state file)
#
# Why the GPIO step matters: stopping arduino-router runs its ExecStopPost, which pulls
# gpiochip1 line 70 ("Linux ready", MCU pin PG13) LOW and pulses line 38 (MCU reset).
# After that reset the MCU loader plays the boot animation on the LED matrix and does NOT
# start your sketch until line 70 goes HIGH again (sketches built with Startup mode =
# "Wait for Linux", the default). So after stopping the router we raise line 70 ourselves.
#
# The line is HELD by a background gpioset (-z, libgpiod v2), because the libgpiod man
# page does not promise a line keeps its value after gpioset exits. take records the
# router's previous state and the holder's PID in $LINK_STATE; give releases the line
# first (the router claims these lines itself) and restarts the router only if it was
# running before. A host program that crashes leaves the UART taken: run apps through
# tools/run_raw.sh, which always gives the link back, or run `link.sh recover`.
#
# Settings (environment):
#   LINK_BAUD        115200
#   LINK_GPIO_MODE   held (default: background gpioset -z) | oneshot (gpioset -t0, 18 Dec method)
#   LINK_READY_NAME  name of the "Linux ready" line, if the board names it; found with
#                    `link.sh status`. When set, its offset is looked up by name, not assumed.
#   LINK_READY_LINE  offset used when no name is set (default 70)
#   LINK_STATE       state file (default /run/apgi-link.state, cleared on reboot)
set -u
CHIP=${LINK_CHIP:-/dev/gpiochip1}
PORT=${LINK_PORT:-/dev/ttyHS1}
BAUD=${LINK_BAUD:-115200}
MODE=${LINK_GPIO_MODE:-held}
STATE=${LINK_STATE:-/run/apgi-link.state}
STATE_LINE=37                    # "ready state" line the router drives low
UNITS="arduino-router-serial.path arduino-router-serial arduino-router"

ready_line() {
  if [ -n "${LINK_READY_NAME:-}" ]; then
    off=$(sudo gpioinfo -c "$CHIP" | sed -n "s/^[[:space:]]*line[[:space:]]*\([0-9]*\):[[:space:]]*\"$LINK_READY_NAME\".*/\1/p" | head -1)
    if [ -z "$off" ]; then
      echo "ERROR: no line named \"$LINK_READY_NAME\" on $CHIP" >&2; return 1
    fi
    echo "$off"
  else
    echo "${LINK_READY_LINE:-70}"
  fi
}

alive() {                         # running, and not a zombie waiting to be reaped
  sudo kill -0 "$1" 2>/dev/null || return 1
  [ "$(sed -n 's/^[0-9]* ([^)]*) \(.\).*/\1/p' "/proc/$1/stat" 2>/dev/null)" != "Z" ]
}

state_get() { [ -f "$STATE" ] && sed -n "s/^$1=//p" "$STATE" | head -1; }

release_line() {
  pid=$(state_get holder_pid)
  if [ -n "$pid" ] && alive "$pid"; then
    sudo kill "$pid" && echo "released the start-gate line (gpioset PID $pid)"
  fi
}

start_router() {
  sudo systemctl unmask --runtime arduino-router arduino-router-serial.path >/dev/null 2>&1
  sudo systemctl start arduino-router arduino-router-serial.path
}

case "${1:-}" in
  take)
    if [ -f "$STATE" ]; then
      echo "Already taken ($STATE exists). Run 'link.sh status', or 'link.sh recover' if it is stale."
      exit 1
    fi
    was_active=$(systemctl is-active arduino-router 2>/dev/null || true)
    line=$(ready_line) || exit 1
    sudo systemctl stop $UNITS
    sudo systemctl mask --runtime arduino-router arduino-router-serial.path >/dev/null
    sleep 1                                   # let the reset pulse finish
    holder=""
    if [ "$MODE" = "held" ]; then
      sudo gpioset -c "$CHIP" -z "$STATE_LINE=0" "$line=1" || { echo "ERROR: gpioset -z failed (libgpiod v2 needed; try LINK_GPIO_MODE=oneshot)"; start_router; exit 1; }
      sleep 0.2
      holder=$(pgrep -n -f "gpioset -c $CHIP -z" || true)
      [ -n "$holder" ] || { echo "ERROR: gpioset holder not running"; start_router; exit 1; }
    else
      sudo gpioset -c "$CHIP" -t0 "$STATE_LINE=0"
      sudo gpioset -c "$CHIP" -t0 "$line=1"
    fi
    printf 'taken_at=%s\nrouter_was=%s\nmode=%s\nready_line=%s\nholder_pid=%s\nport=%s\n' \
      "$(date -Iseconds)" "${was_active:-unknown}" "$MODE" "$line" "$holder" "$PORT" | sudo tee "$STATE" >/dev/null
    sleep 2                                   # boot animation ends, setup() runs
    if sudo fuser -s "$PORT" 2>/dev/null; then
      echo "ERROR: something still holds $PORT:"; sudo fuser -v "$PORT"
      echo "Rolling back this take (line released, router restored)."
      release_line
      sudo systemctl unmask --runtime arduino-router arduino-router-serial.path >/dev/null
      if [ "$was_active" = "active" ] || [ -z "$was_active" ]; then
        sudo systemctl start arduino-router arduino-router-serial.path
      fi
      sudo rm -f "$STATE"
      exit 1
    fi
    sudo stty -F "$PORT" "$BAUD" raw -echo -crtscts
    echo "UART free at $BAUD baud; start gate line $line held high ($MODE). The LED matrix animation should have stopped. Run an app."
    ;;
  give)
    if [ ! -f "$STATE" ]; then
      echo "No saved take state ($STATE): starting the router (same as 'recover')."
      start_router
      echo "UART returned to arduino-router (App Lab works again)"; exit 0
    fi
    release_line
    was=$(state_get router_was)
    sudo systemctl unmask --runtime arduino-router arduino-router-serial.path >/dev/null
    if [ "$was" = "active" ] || [ "$was" = "unknown" ]; then
      sudo systemctl start arduino-router arduino-router-serial.path
      echo "UART returned to arduino-router (App Lab works again)"
    else
      echo "arduino-router was '$was' before take: left stopped, units unmasked"
    fi
    sudo rm -f "$STATE"
    ;;
  recover)
    release_line
    pkill_out=$(sudo pkill -f "gpioset -c $CHIP -z" 2>&1 || true)
    [ -n "$pkill_out" ] && echo "$pkill_out"
    start_router
    sudo rm -f "$STATE"
    echo "Recovered: router started, units unmasked, any start-gate holder stopped."
    ;;
  status)
    echo "arduino-router: $(systemctl is-active arduino-router 2>/dev/null || true) ($(systemctl is-enabled arduino-router 2>/dev/null || true))"
    sudo fuser -v "$PORT" || echo "$PORT: nobody holds it"
    sudo gpioinfo -c "$CHIP" | grep -E "line +($STATE_LINE|38|${LINK_READY_LINE:-70}):"   # read-only; gpioget would steal the line
    if [ -f "$STATE" ]; then
      echo "take state ($STATE):"; sed 's/^/  /' "$STATE"
      pid=$(state_get holder_pid)
      if [ -n "$pid" ]; then
        if alive "$pid"; then echo "  holder PID $pid: running"
        else echo "  WARNING: holder PID $pid is gone: the start gate is no longer held (run 'link.sh recover')"; fi
      fi
    else
      echo "no take state: the UART belongs to arduino-router (or was taken before a reboot)"
    fi
    ;;
  *) echo "usage: $0 take|give|status|recover"; exit 1 ;;
esac
