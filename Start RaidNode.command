#!/bin/bash
# Double-click (macOS) to start RaidNode. The first run sets everything up by itself.
cd "$(dirname "$0")" && exec bash launcher/bootstrap.sh "$@"
