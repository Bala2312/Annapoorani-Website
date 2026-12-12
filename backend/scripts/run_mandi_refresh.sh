#!/usr/bin/env sh
set -eu

repository_root="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$repository_root"
export PYTHONPATH="$repository_root/backend${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON_EXECUTABLE:-python}" -m app.ops.mandi_refresh_job
