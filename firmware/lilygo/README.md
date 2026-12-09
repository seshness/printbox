# LILYGO T-Display S3 controller

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Build and test from the repository root. To flash the non-touch T-Display S3,
connect it with a USB data cable and replace the upload port with its device path.

```sh
uv run --locked --group firmware pio run -d firmware/lilygo
sh firmware/lilygo/tests/run-native.sh
uv run --locked --group firmware pio run -d firmware/lilygo -t upload --upload-port /dev/cu.usbmodemEXAMPLE
```

Printbox firmware responds to Arduino's 1200-baud USB touch. PlatformIO waits
for the loader on the same physical USB port and uploads with `esptool`. A
factory sketch may already support automatic upload. If the board is running
earlier Printbox firmware with USB reset disabled, the first upload of this
version may need the manual procedure below. Subsequent uploads can use the
running controller's USB port.

If the uploader cannot connect, [enter download mode with BOOT and RST](../../docs/firmware.md#firmware-download-mode).
Use the USB device path shown after entering download mode.

## Flash over SSH

On the Debian appliance, use a checkout of the revision to flash and install
[the same uv tools](../../docs/workstation.md). The administrator running the
upload needs access to `/dev/print-appliance` in application mode and to the
`dialout` serial device in download mode. If needed, grant both groups once
and reconnect the SSH session for group membership to take effect.

```sh
sudo usermod -aG print-appliance-serial,dialout "$(id -un)"
```

From the repository root on the appliance, run the updater.

```sh
sh firmware/lilygo/flash-on-appliance.sh
```

It builds before stopping the management daemon, uploads over USB, and checks
that the same controller returns on `/dev/print-appliance`. The updater restores
the daemon if it was running before the upload. Confirm that the screen shows
host status and the daemon reports a controller handshake.

The updater uses `sudo` to manage the daemon. If Linux still shows the old USB
interface after the Arduino touch, it runs `usbreset` against that one USB
device so the loader can re-enumerate.

## Local controls

See the [button and portal reference](../../docs/firmware.md#local-controls)
and [bench tutorial](../../docs/controller-bench.md).

## Hardware release gates

Use the [controller checklist](../../docs/deployment.md#controller-hardware-release-gates).
