#!/bin/sh
# link.sh take|give|status
#   take : free the internal UART (/dev/ttyHS1) for the APGI apps
#   give : hand it back to arduino-router (App Lab works again)
#   status: show who owns the UART and the state of the "Linux ready" line
#
# Why the GPIO step matters: stopping arduino-router runs its ExecStopPost,
# which pulls gpiochip1 line 70 ("Linux ready", MCU pin PG13) LOW and pulses
# line 38 (MCU reset). After that reset the MCU loader plays the boot
# animation on the LED matrix and does NOT start your sketch until line 70
# goes HIGH again (sketches built with Startup mode = "Wait for Linux", the
# default). So after stopping the router we raise line 70 ourselves.
CHIP=/dev/gpiochip1
PORT=/dev/ttyHS1
BAUD=${LINK_BAUD:-115200}

case "$1" in
  take)
    sudo systemctl stop arduino-router-serial.path arduino-router-serial arduino-router
    sudo systemctl mask --runtime arduino-router arduino-router-serial.path >/dev/null
    sleep 1                                   # let the reset pulse finish
    sudo gpioset -c $CHIP -t0 37=0            # same "ready state" the router sets
    sudo gpioset -c $CHIP -t0 70=1            # tell the MCU loader Linux is up -> sketch starts
    sleep 2                                   # boot animation ends, setup() runs
    if sudo fuser -s $PORT 2>/dev/null; then
      echo "WARNING: something still holds $PORT:"; sudo fuser -v $PORT
      exit 1
    fi
    sudo stty -F $PORT $BAUD raw -echo -crtscts
    echo "UART free at $BAUD baud. The LED matrix animation should have stopped. Run an app."
    ;;
  give)
    sudo systemctl unmask --runtime arduino-router arduino-router-serial.path >/dev/null
    sudo systemctl start arduino-router arduino-router-serial.path
    echo "UART returned to arduino-router (App Lab works again)"
    ;;
  status)
    systemctl is-active arduino-router
    sudo fuser -v $PORT || echo "$PORT: nobody holds it"
    sudo gpioinfo -c $CHIP | grep -E 'line +(37|38|70):'   # read-only; gpioget would steal the line
    ;;
  *) echo "usage: $0 take|give|status"; exit 1 ;;
esac
