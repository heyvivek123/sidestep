#!/bin/sh
# Starts Sidestep on Linux or macOS. The first run installs what it needs into its own folder.
cd "$(dirname "$0")" || exit 1
# Named after the system, so a folder copied from another computer still works.
ENV=.venv-$(uname -s)
for candidate in python3.14 python3.13 python3.12 python3.11 python3; do
  if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    PYTHON=$candidate
    break
  fi
done
if [ -z "$PYTHON" ]; then
  echo "Sidestep needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and run this again."
  exit 1
fi
if [ ! -f "$ENV/ready" ] || [ ! -x "$ENV/bin/python" ]; then
  echo "Setting up Sidestep. This happens only once."
  "$PYTHON" -m venv --clear "$ENV" && "$ENV/bin/python" -m pip install --quiet -e . && touch "$ENV/ready" || exit 1
fi
exec "$ENV/bin/python" -m sidestep "$@"
