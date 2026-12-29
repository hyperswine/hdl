#!/bin/sh
# Start with a freshly booted counter-enabled retained-test desktop.
# Keep QLink open between actions so delayed reports are never discarded.
# Pass the UART path explicitly. This script sends pointer and key events.
set -eu
port=${1:?usage: desktop-ipc.sh UART >capture.log}
exec "${QHOST:-qhost}" script "$port" --spectre-mpu --wait 60 \
  delay 1500 move 860 330 delay 500 move 940 520 delay 500 move 500 340 delay 800 \
  click 46 115 expect 'live=1 geometry=3' 155 delay 1500 \
  click 46 182 expect 'rows first' 175 delay 1800 delay 1000 \
  delay 450 key 107 expect 'rows last' 80 delay 600 key 102 expect 'rows first' 80 \
  delay 750 key 107 expect 'rows last' 80 delay 600 key 102 expect 'rows first' 80 delay 1400 delay 1000 \
  delay 500 drag 250 90 302 111 expect 'geometry=31' 105 delay 1600 \
  drag 731 472 775 504 expect 'geometry=63' 105 delay 1800 delay 1000 \
  delay 650 drag 154 125 334 161 expect 'headers 164,93,617 328,144,573' 75 \
  delay 2000 drag 430 164 250 128 expect 'headers 164,93,617 148,108,573' 75 delay 2700 delay 3000
