# LILYGO firmware reference

![Diátaxis category: Reference](https://img.shields.io/badge/Di%C3%A1taxis-Reference-6f42c1)
<!-- Diátaxis: https://diataxis.fr/ -->

The firmware targets the stock 1.9-inch ST7789 non-touch T-Display S3. It uses
PlatformIO Core 6.1.19, Espressif32 6.9.0, Arduino-ESP32 2.0.17 and TFT_eSPI
2.5.43. [Build configuration](../firmware/lilygo/platformio.ini) ·
[Build and flash commands](../firmware/lilygo/README.md)

The firmware identifies itself over USB as `Printbox-Controller`. USB CDC ACM
is the standard that exposes its serial port as `/dev/ttyACM*` on Linux. The
USB interface number identifies the serial function within the device. The
host uses the port at nominal 115200 baud to exchange status and Wi-Fi setup
messages. It asserts DTR and uses the stable `/dev/print-appliance` link. The
USB driver uses the board MAC for its stable USB serial number. The
protocol boot ID changes on reset and when CDC recovery invalidates an
established link. [USB protocol reference](usb-protocol.md)

## Local controls

| Control | Behavior |
| --- | --- |
| SETUP (GPIO14) | Hold for three seconds and release to open a fresh setup window while the computer is responding. Release at ten seconds or later to leave setup unchanged. A candidate already being checked keeps its current session. |
| Either button | Wakes the display. A short press while awake cycles status details. The backlight turns off after 30 seconds. |
| Wi-Fi names | The display uses a placeholder for non-ASCII characters. The browser and USB protocol preserve the original UTF-8 SSID. |

## Firmware download mode

An upload can start from a running controller using Arduino's 1200-baud USB
touch. PlatformIO opens and closes the application serial port at 1200 baud,
finds the ESP32-S3 loader on the same USB connection, flashes the image, and
uses Espressif's watchdog reset to boot the application over native USB.
[Arduino upload convention](https://docs.arduino.cc/arduino-cli/platform-specification/#1200-bps-bootloader-reset)
· [Upload from the Debian host](../firmware/lilygo/README.md#flash-over-ssh)

Use the buttons for recovery if the running firmware does not enter the loader.
With the screen facing you and the USB-C port at the bottom, **BOOT** is the
left orange button and **SETUP** is the right orange button. **RST** is a
separate small button on the left edge near the USB-C port. It is on the
right edge when viewed from the back. [LILYGO button diagram](https://wiki.lilygo.cc/products/t-display-series/t-display-s3/index/image/t-display-s3-pin.jpg)

1. Leave the USB data cable connected and hold **BOOT**.
2. While holding **BOOT**, press and release **RST**.
3. Release **BOOT**. The board is ready for the firmware upload.
4. After the upload completes, tap **RST** if the board stays in download mode.
   [LILYGO download mode instructions](https://wiki.lilygo.cc/products/t-display-series/t-display-s3/#faq)

Keep a known-good image and the BOOT/RST procedure available for recovery if the
controller firmware cannot start.

## Setup portal

The screen shows the setup SSID, per-session key and `http://192.168.4.1/`.
Open that address manually when the phone skips the captive page. The access
point uses WPA2 on channel 1 and accepts up to two devices. The portal closes
after five minutes of inactivity, fifteen minutes total, ten seconds after
success, or when the user closes it from the page.

The host scans for networks and validates credentials. A valid host heartbeat
allows scanning and submission. Select a scan result or type the network name
manually, including for hidden WPA2/WPA3 Personal networks.
[Phone instructions](family-recovery.md)

## Test coverage

The native tests use a fake host and a monotonic clock. They cover the 4096-byte
UTF-8 JSONL boundary, CDC resynchronization, host and controller boot changes,
scan and credential correlation, retry and expiration, button release thresholds,
bounded HTTP requests, same-origin and CSRF validation, and captive DNS replies.
[Controller hardware release gates](deployment.md#controller-hardware-release-gates)
