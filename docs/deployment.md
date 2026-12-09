# Deployment

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Provision `printbox1` first, then repeat on `printbox2` with its own Tailscale
identity, SSH host keys, Wi-Fi interface and controller. Keep a
keyboard and HDMI console available for the initial setup and each recovery test.
Set up the Ansible tools on your [workstation](workstation.md) first.

## Debian and primary connectivity

1. Install Debian 13 amd64 with UEFI, minimal system utilities and OpenSSH.
   Set the correct hostname, create a named sudo administrator, and install
   their SSH public key. Confirm key-based login in a second session. Enable
   automatic power-on after AC loss in BIOS and verify it by power cycling.
   If the administrator uses a sudo password, add `--ask-become-pass` to the
   playbook invocation and enter it at the terminal prompt.
2. Ensure the Debian APT sources use the Trixie codename, include
   `non-free-firmware`, and enable the `trixie-security` suite. Record the
   kernel, firmware, BIOS and actual Wi-Fi card. Start with the factory radio
   and verify the AX210 separately if fitted.
3. Copy the [example inventory](../ansible/inventory.example.yml) to
   `ansible/inventory.yml`. Set the real SSH administrator, current host address
   and Wi-Fi interface used for the controller's local recovery. Set
   `printbox_timezone` in that inventory if the appliance needs a timezone
   other than `Etc/UTC`. During bootstrap the host address may be a temporary
   LAN address on a trusted wired segment. List the actual recovery ports in
   `printbox_ssh_ethernet_interfaces` to provision their DHCP profiles.
4. Install the base packages, NetworkManager, Tailscale and CUPS. Bootstrap
   stages the CUPS packages with service autostart suppressed. The full play
   configures the printer listener after verifying the tailnet firewall.

   ```sh
   uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
     --limit printbox1 -e printbox_bootstrap_only=true
   ```

5. At the console, hand the Wi-Fi adapter and any listed Ethernet ports over
   to NetworkManager. Check `/etc/network/interfaces`, its includes and
   systemd-networkd for conflicting settings. Keep loopback and the console
   available. Start NetworkManager and verify device ownership.

   ```sh
   sudo systemctl enable --now NetworkManager
   nmcli device status
   ```

6. [Install saved Wi-Fi profiles](wifi.md) for the household and emergency phone
   networks using Ansible Vault. Use the [interactive nmcli fallback](wifi.md#interactive-nmcli-fallback)
   if you need to enter credentials at the console. Verify both networks before
   enrolling in Tailscale. See the [USB adapter requirements](wifi.md#usb-network-adapters)
   if you plan to use a USB Wi-Fi or Ethernet adapter.

## Unattended security updates

Bootstrap and full provisioning enable daily Debian `trixie-security`
updates and disable automatic reboots. To apply these settings separately on
`printbox1`, use the existing inventory.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 --tags unattended-upgrades
```

After applying, check the effective APT policy and the scheduled timers on the
appliance. Review any later local APT configuration that overrides the policy.

```sh
apt-config dump | grep -E '^(APT::Periodic::|Unattended-Upgrade::(Origins-Pattern|Allowed-Origins|Automatic-Reboot)\b)'
systemctl is-enabled apt-daily.timer apt-daily-upgrade.timer
systemctl list-timers --all apt-daily.timer apt-daily-upgrade.timer
sudo unattended-upgrade --dry-run --debug
```

## Tailnet access

Define `tag:printserver` and apply grants for approved printing and admin
identities. Merge this example into the existing policy and check all other
grants that match either appliance.

```json
{
  "groups": {
    "group:print-operators": ["operator@example.com"],
    "group:print-admins": ["admin@example.com"]
  },
  "tagOwners": {
    "tag:printserver": ["group:print-admins"]
  },
  "grants": [
    {"src": ["group:print-operators"], "dst": ["tag:printserver"], "ip": ["tcp:631"]},
    {"src": ["group:print-admins"], "dst": ["tag:printserver"], "ip": ["tcp:22"]}
  ]
}
```

Enroll each appliance interactively. Use its actual hostname in the command.

```sh
sudo tailscale up --hostname=printbox1 --advertise-tags=tag:printserver --ssh=false
tailscale status
tailscale ip -4
```

Set the inventory host address to the appliance's tailnet DNS name or IP.
Confirm that a fresh OpenSSH session works on TCP 22. The play uses a key.
After full provisioning, OpenSSH accepts keys and nonempty local account
passwords over Tailscale and the configured Ethernet interfaces. Root login is
disabled. If needed, set the administrator's password from the console with
`sudo passwd <admin>` and save it in your password manager. Find the wired
address with `ip -br address`. If another profile was already active on the
port, activate `Printbox wired <interface>` from the console before testing.

Keep the console available while establishing the firewall. The play checks the
tailnet path, arms a host-local rollback timer, and verifies a fresh SSH
connection before persisting the rules. CUPS accepts remote printing over
Tailscale. Verify the password path separately from each allowed network.

```sh
ssh -o PreferredAuthentications=password -o PubkeyAuthentication=no admin@HOST
```

To apply the firewall and CUPS listener to a box with saved Wi-Fi profiles and
Tailscale already configured, select both tags in one playbook run.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 --tags firewall,printing-listener
```

## Printer and controller

Plug one USB printer into the provisioned box, turn it on, and give it a few
seconds to initialize. For a supported printer, CUPS creates `letters` using
the printer's default media. The monitor checks on boot, on USB attachment or
removal, and every five minutes once idle. Check the queue and send an A4 test
page. Unplug and reconnect the same printer, then print again.

```sh
lpstat -t
lp -d letters /path/to/test.pdf
```

On a box with CUPS already set up, you can enable just USB printer setup with
the command below. Use the full provisioning play to set up Tailscale and the
CUPS listener when preparing a fresh appliance.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 --tags printing-auto
```

See the [printer backend reference](provisioning.md#printing) for legacy and
explicit queue setup. For an explicit backend, discover the actual device URI
and compatible driver with `lpinfo -v` and `lpinfo -m`. Choose A4 after
checking the printer options.

For the display and portal, [flash the controller](../firmware/lilygo/README.md)
and plug it into the host using a USB-A-to-C data cable. Set
`printbox_management_enabled: true`. Ansible discovers the single attached
`Printbox-Controller` and uses its exact USB identity for `/dev/print-appliance`.
If several are attached, disconnect the spares or set the quoted
`printbox_serial_usb_serial` from the discovery error or `ID_SERIAL_SHORT`.

If the flash verifies and the board stays in download mode, reconnect the
controller's USB cable to boot it. Espressif's watchdog reset can also boot
an ESP32-S3 over native USB Serial/JTAG. [Espressif reset options](https://docs.espressif.com/projects/esptool/en/latest/esp32s3/esptool/advanced-options.html)

```sh
ls -l /dev/serial/by-id/ /dev/serial/by-path/
udevadm info --query=property --name=/dev/ttyACM0
```

Substitute the actual device node when inspecting it. Existing inventories
with all four explicit USB selectors still work with earlier firmware. Apply
and then repeat the playbook to check convergence.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml --limit printbox1
sudo cupsd -t
lpstat -t
sudo systemctl status print-appliance
```

To add the controller to an already bootstrapped appliance, connect it, enable
management in inventory and run just that role.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 --tags management
```

From a separate network, [connect to the printer over Tailscale](connect-printer.md)
and verify that a one-page test document arrives.

## Verify a cold boot

Keep access to the box and its power button. Shut it down cleanly with `sudo
systemctl poweroff`. After the power light goes out, start timing and press
the power button. Record when the display shows host status, SSH responds
over Tailscale, and the `letters` queue accepts a test job. Check wired SSH
from the configured Ethernet network.

On a GRUB host, the visible menu waits two seconds on a normal boot and 30
seconds after a recorded boot failure. Run `systemd-analyze time` after
connecting to check Linux startup separately from the physical power-on time.

## First release checklist

Record dates, package and firmware versions, the backend tested, and pass/fail
evidence against each host. Keep the full matrix in the
[design](design.md#14-acceptance-test-matrix).

| Check | Evidence to capture |
| --- | --- |
| Baseline | Factory radio and AX210 if fitted. Cold boot, one-second and longer AC cuts, silent display timeout and alternate recovery boot. Check the clock after unplugging and inspect eMMC lifetime fields with `sudo mmc extcsd read /dev/mmcblk0` if that is the installed drive. |
| USB networking | For each adapter in use, verify Linux driver and firmware support, Wi-Fi association from an available saved profile or a usable Ethernet DHCP lease, and physical hotplug. Confirm the controller scans and recovers on its configured interface. |
| Normal failures | Wi-Fi returns after router reboot, a failed handshake and an overnight outage. ISP-only and tailnet outages leave Wi-Fi client mode intact. Verify the emergency hotspot from an external network, including its first connection. |
| Wi-Fi change | Wrong passphrase, DHCP failure, new SSID and passphrase, same SSID with a new passphrase, and valid local Wi-Fi with the ISP offline. |
| Interrupted recovery | Pull USB, restart the daemon, reset the ESP32 and power-cycle the host at multiple transaction phases. Verify old profiles, no stuck AP and reconnection. |
| Phone setup | Test captive detection and the manual URL on the actual iOS and Android phones. Verify timed closure, both buttons and USB re-enumeration. |
| Printing | Remote GUI and IPP, A4, printer/USB interruption, queued jobs across reboot, spool retention, and paper/toner errors the printer can report. |
| Access and rebuild | Test keys and passwords on Tailscale and configured Ethernet, root and Wi-Fi LAN denial, wired access with Tailscale stopped, and a fresh SSH session after reboot. Test encrypted restore and re-enrollment with a unique identity. |
| Firewall recovery | With the console available, boot with the primary rules moved aside, then with both full copies moved aside. Verify SSH in each case, blocked IPP under the minimal policy, and restoration after provisioning. |

Run the week-long soak on each host before shipping. For supervised watchdog
testing, record `/sys/class/watchdog/watchdog0/identity`, set
`printbox_hardware_watchdog_enabled: true`, and apply `--tags host-recovery`.
The hardware watchdog takes effect on reboot. Check the effective timeout with
`systemctl show -p RuntimeWatchdogUSec` and confirm an actual reset on the bench.
Test that an unresponsive daemon restarts without rebooting the host.

### Controller hardware release gates

These gates are pending. Record results on the stock board and local appliance.
See the [Phase B and C release gates](design.md#13-implementation-phases-and-release-gates).

| Gate | Verify |
| --- | --- |
| Display and buttons | Orientation, readability, backlight and 30-second timeout, GPIO0/GPIO14 polarity, boot-held and bouncing inputs, and release behavior at three and ten seconds. |
| USB CDC | Verify discovery, rejection of download mode and ambiguous ports, and stable `/dev/print-appliance` after reattach. Check DTR, status cadence, stale indication and daemon restart during setup. |
| Firmware recovery | Keep a known-good binary. Install a build with Arduino USB reset, then run the [SSH updater](../firmware/lilygo/README.md#flash-over-ssh) twice without button presses. Verify the stable device link and daemon handshake after each run. Test physical BOOT/RST recovery separately. |
| Portal | WPA2 join, DHCP and DNS, captive assistant and manual URL on iOS and Android, client limits, invalid HTTP requests, throttling, inactivity and absolute expiry, and successful first and repeated AP sessions. |
| Host transaction | WPA2 and WPA3, hidden and non-ASCII SSIDs, wrong credentials, DHCP failure, ISP outage, duplicate submits, rollback and power loss. Verify normal NetworkManager reconnect with the controller disconnected. |
| Local status | Printer ready, printing, printer attention, reconnecting, waiting for IP, internet or tailnet trouble, and stale computer status on the physical display. |
