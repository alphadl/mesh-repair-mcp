#!/bin/sh
set -u
cd "$(dirname "$0")" || exit 1
python3 -I install.py --open
result=$?
if [ "$result" -ne 0 ]; then
    printf '%s\n' 'Setup failed. Check that Python 3.10+ and pip are available.'
fi
printf '%s' 'Press Return to close. '
read -r answer
exit "$result"
