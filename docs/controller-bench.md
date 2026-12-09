# Try the Wi-Fi setup portal on a bench controller

![Diátaxis category: Tutorial](https://img.shields.io/badge/Di%C3%A1taxis-Tutorial-blue)
<!-- Diátaxis: https://diataxis.fr/ -->

Use a flashed T-Display S3, a USB data cable and a phone. The mock host
supplies scan results and simulates a join. Use a placeholder password
throughout. [Flash the controller](../firmware/lilygo/README.md) ·
[Set up workstation dependencies](workstation.md#run-local-checks)

1. Connect the board to your workstation and identify its serial port. From
   the repository root, substitute that port in this command.

   ```sh
   uv run --locked --group dev python protocol/fake_host.py --serial-device /dev/cu.usbmodemEXAMPLE
   ```

2. Wait for the display to show host status. Hold **SETUP** for three seconds
   and release. Join the network shown on the display from your phone, using
   the displayed setup password. If the portal stays closed in the browser,
   open `http://192.168.4.1/` and choose to stay connected if the phone reports
   no internet.
3. Scan for Wi-Fi, select **Example Home** and submit `example-password`.
   After a short wait, the portal reports success. The controller closes
   the setup network about ten seconds later.
4. Stop the mock host with Ctrl+C and restart it with `--reject`.

   ```sh
   uv run --locked --group dev python protocol/fake_host.py --serial-device /dev/cu.usbmodemEXAMPLE --reject
   ```

5. Open a fresh setup session and submit the same sample credentials. The
   portal says the computer could not join the network and lets you try again.
   Close the portal, return the phone to its normal Wi-Fi and stop the mock
   host with Ctrl+C.

You have exercised the controller's setup flow with both simulated outcomes.
The [USB protocol reference](usb-protocol.md) describes how the host and
controller exchange scan and credential results.
