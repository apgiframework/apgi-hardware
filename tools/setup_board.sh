#!/bin/sh
# Run once on the UNO Q (Debian 13) to install what the Linux side of the apps needs.
set -e
sudo apt update
sudo apt install -y python3-serial python3-numpy python3-scipy python3-matplotlib
python3 -c "import serial, numpy, scipy, matplotlib; print('APGI apps: Python packages OK')"
ls -l /dev/ttyHS1
