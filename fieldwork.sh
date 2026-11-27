#!/bin/sh
set -eu
base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LD_LIBRARY_PATH="$base/runtime/linux/lib"
FIELDWORK_TK_ROOT="$base/runtime/linux/lib"
desktop="$base/runtime/linux/desktop"
if LD_LIBRARY_PATH="$desktop:$LD_LIBRARY_PATH" "$base/runtime/linux/bin/python3.12" -IB -c 'from ctypes import CDLL; import sys; CDLL(sys.argv[1])' "$desktop/libtk8.6.so" 2>/dev/null; then
    FIELDWORK_TK_ROOT="$desktop"
    LD_LIBRARY_PATH="$desktop:$LD_LIBRARY_PATH"
fi
export LD_LIBRARY_PATH FIELDWORK_TK_ROOT
exec "$base/runtime/linux/bin/python3.12" -I -B "$base/viewer/start.py" "$@"
