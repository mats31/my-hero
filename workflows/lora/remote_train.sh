#!/usr/bin/env bash
# Runs on the rented machine: one training run, detached from the SSH session.
# Usage: HF_TOKEN is read from the first line of stdin, so it is never written to disk
# and never appears in a command line.  remote_train.sh <config.yaml> <log name>
set -euo pipefail
read -r HF_TOKEN
export HF_TOKEN HF_HOME=/workspace/hf HF_HUB_ENABLE_HF_TRANSFER=0
cd /workspace/ai-toolkit
# The trainer's libraries are installed in the image's own Python, next to its PyTorch.
nohup python3 run.py "$1" > "/workspace/$2.log" 2>&1 < /dev/null &
echo $! > "/workspace/$2.pid"
echo "started pid $(cat /workspace/$2.pid)"
