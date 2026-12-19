#!/bin/sh
# link.sh take|give - free the internal UART for the apps, or hand it back to App Lab.
case "$1" in
  take) sudo systemctl stop arduino-router && sudo stty -F /dev/ttyHS1 115200 raw -echo && echo "UART free: run an app" ;;
  give) sudo systemctl start arduino-router && echo "UART returned to arduino-router (App Lab works again)" ;;
  *) echo "usage: $0 take|give"; exit 1 ;;
esac
