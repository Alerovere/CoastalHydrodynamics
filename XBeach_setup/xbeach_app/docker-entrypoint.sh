#!/bin/sh
# Run the app as the owner of the mounted /workspace, so it can write there and the
# files it creates belong to the host user (macOS and Linux bind mounts alike).
set -eu

if [ "$(id -u)" = "0" ]; then
    uid=$(stat -c %u /workspace)
    gid=$(stat -c %g /workspace)
    # A workspace owned by root (e.g. a Docker named volume) is handed to the default app user.
    if [ "$uid" = "0" ]; then
        uid=1000; gid=1000
        chown "$uid:$gid" /workspace
    fi
    export HOME=/tmp/xbsetup-home USER=xbsetup LOGNAME=xbsetup
    mkdir -p "$HOME"
    chown "$uid:$gid" "$HOME"
    exec setpriv --reuid="$uid" --regid="$gid" --clear-groups -- "$@"
fi

# Already started as a non-root user (e.g. `docker run --user ...`).
export HOME="${HOME:-/tmp/xbsetup-home}"
mkdir -p "$HOME" 2>/dev/null || true
exec "$@"
