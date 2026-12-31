#!/bin/bash
set -euo pipefail
if [[ $# -ne 2 || ! "$1" =~ ^[0-9]+$ ]]; then
  echo "Usage: $0 WINDOW_ID OUTPUT.mov" >&2
  exit 2
fi
if [[ -e "$2" ]]; then
  echo "Output already exists." >&2
  exit 1
fi
umask 077
# Let the recording finish naturally so macOS finalizes the file.
/usr/sbin/screencapture -x -k -v -V 80 -l "$1" "$2"
