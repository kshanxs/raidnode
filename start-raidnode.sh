#!/bin/bash
# Linux: run ./start-raidnode.sh to start RaidNode (first run sets everything up).
cd "$(dirname "$0")" && exec bash launcher/bootstrap.sh "$@"
