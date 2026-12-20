#!/bin/sh
# Copy the Pi code to the frame and restart the service (if installed).
set -e
cd "$(dirname "$0")"
rsync -av --exclude '__pycache__' --exclude 'frame.env' pi/ bjoern@inky-frame.local:~/inky-frame/
ssh bjoern@inky-frame.local 'systemctl is-enabled --quiet inky-frame 2>/dev/null && sudo systemctl restart inky-frame || true'
