#!/bin/sh
# Keep the POSIX entry point; selection is implemented with argv-safe probes.
set -eu
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec "${PYTHON:-python3}" "$script_dir/check-lxdialog.py" "$@"
