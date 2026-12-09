#!/bin/sh
set -eu

project=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
cd "$project"

controller=/dev/print-appliance
service=print-appliance.service
device=$(readlink -e "$controller") || {
    echo "Connect the provisioned controller and verify $controller is present." >&2
    exit 1
}
if [ ! -c "$device" ] || [ ! -r "$device" ] || [ ! -w "$device" ]; then
    echo "The current account needs read/write access to $controller." >&2
    exit 1
fi

mkdir -p .pio
exec 9>.pio/appliance-upload.lock
flock -n 9 || { echo "An appliance firmware upload is already running from this checkout." >&2; exit 1; }

uv run --locked --group firmware pio run

properties=$(udevadm info --query=property --name="$controller")
serial=$(printf '%s\n' "$properties" | sed -n 's/^ID_SERIAL_SHORT=//p')
[ -n "$serial" ] || { echo "The controller is missing its USB serial number." >&2; exit 1; }

# Restore the previous service state even if upload fails or the SSH terminal closes.
restore_service=false
# ShellCheck does not follow the EXIT trap into this function.
# shellcheck disable=SC2317
cleanup() {
    result=$1
    if "$restore_service"; then
        sudo -n systemctl start "$service" || result=1
    fi
    exit "$result"
}
trap 'cleanup "$?"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

sudo -v
if systemctl is-active --quiet "$service"; then
    restore_service=true
    sudo -n systemctl stop "$service"
fi

PRINTBOX_APPLIANCE_UPLOAD=1 uv run --locked --group firmware pio run \
    --target nobuild --target upload --upload-port "$controller"

for _ in $(seq 1 30); do
    if properties=$(udevadm info --query=property --name="$controller" 2>/dev/null) &&
        printf '%s\n' "$properties" | grep -Fxq "ID_SERIAL_SHORT=$serial" &&
        printf '%s\n' "$properties" | grep -Fxq 'ID_MODEL=Printbox-Controller'; then
        echo "The updated controller is back on $controller."
        exit 0
    fi
    sleep 1
done

echo "Upload completed, but the controller did not return on $controller. See the firmware recovery guide." >&2
exit 1
