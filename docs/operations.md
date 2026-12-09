# Operations

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Connect over the tailnet or a configured wired Ethernet interface using SSH,
then run these checks on the appliance you are troubleshooting.

```sh
systemctl --failed
nmcli device status
nmcli connection show --active
ip route
tailscale status
lpstat -t
journalctl -u NetworkManager -u tailscaled -u cups -u print-appliance --since '-30 min'
df -h /
```

The system journal is capped at 64 MiB in RAM and starts fresh after a
reboot. Capture relevant `journalctl -b` output before restarting a host if you
need it for diagnosis. Compressed RAM swap has priority over the Debian disk
swap. Use `swapon --show` to check actual swap use.

| Symptom | Action |
| --- | --- |
| Display says reconnecting | Give the router time to recover. NetworkManager keeps retrying. |
| Wi-Fi connected, remote access unavailable | Check router/ISP and Tailscale separately. Verify remote reachability from another authorized tailnet peer. |
| USB network adapter unavailable | Check `nmcli device status` and verify the adapter is managed, has a working driver and firmware, and can see a saved Wi-Fi network or get a usable Ethernet DHCP lease. Check physical hotplug on the appliance. [USB adapter behavior](wifi.md#usb-network-adapters) |
| Home Wi-Fi changed | Use the [family recovery card](family-recovery.md). If setup fails, use the tested phone hotspot and regain an SSH session. |
| Display blank | Press a button. Check the controller's USB data cable if it stays blank. Printing and Wi-Fi operate independently of the display. |
| Printer needs attention | Check power, USB, toner and A4 paper. Inspect `lpstat -t` before retrying an uncertain job. CUPS may retry after a USB fault, and an ambiguous completion can produce duplicates. |
| Host down | Check mains and the host power light. If local power cycling does not recover it, use a keyboard and HDMI console and follow the [recovery instructions](../recovery/README.md). |

Validate CUPS configuration with `sudo cupsd -t`. If the queue has stopped,
diagnose the cause before using `sudo cupsenable letters` or
`sudo cupsaccept letters`. Keep the source PDF until the destination queue
accepts it. Job completion describes the scheduler's result.

Update kernel, radio firmware and Tailscale in a maintenance window, one host
at a time. Check `/run/reboot-required`, apply reviewed updates and reboot with
the console or tested wired access available. Confirm a fresh tailnet SSH
session, printer status and controller status before updating a second box.
Test automatic Debian security upgrades with
`sudo unattended-upgrade --dry-run`, and verify there is no automatic reboot.
Keep at least 20% free space. Save an encrypted backup before changes that
could affect access. If using an external monitor, measure IPP and SSH from an
authorized tailnet peer and alert after a sustained failure. Use queue and
service status only in alerts. On the display, `CHECK TAILSCALE` reflects the
local Tailscale daemon. `INTERNET LIMITED` reflects NetworkManager's connectivity
check when that check is enabled and configured. Inspect the firewall boot path
with `sudo journalctl -u printbox-firewall -b`.

If both appliances share a trusted wired LAN, an authorized peer can be a jump
host to a box whose Tailscale path is down. On the workstation, connect via
`ssh -J admin@PEER_TAILNET admin@BOX_WIRED_IP` after testing both paths. A smart
plug can power-cycle the thin client if the plug is still reachable. Test AC
restore in BIOS first and use the console for recovery after failed boots.
