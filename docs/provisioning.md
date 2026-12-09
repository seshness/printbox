# Ansible provisioning reference

![Diátaxis category: Reference](https://img.shields.io/badge/Di%C3%A1taxis-Reference-6f42c1)
<!-- Diátaxis: https://diataxis.fr/ -->

## Inventory and play modes

The playbook provisions one Debian 13 amd64 host at a time. Each inventory entry
needs a verified non-root SSH administrator with a provisioned key and sudo,
an address on TCP 22, and the actual Wi-Fi interface. Debian APT sources need
Trixie `main` and `non-free-firmware`.
[Example inventory](../ansible/inventory.example.yml) · [Group defaults](../ansible/group_vars/printboxes.yml)

| Mode | Behavior |
| --- | --- |
| Bootstrap | Installs base packages, NetworkManager, Tailscale and stock CUPS. Package scripts are prevented from starting CUPS during bootstrap. |
| Wi-Fi with `--tags wifi` and bootstrap enabled | Installs common USB network firmware, enables NetworkManager for boot and saves the profiles supplied via the Vault workflow. [Wi-Fi guide](wifi.md) |
| Firmware with `--tags network-firmware` | Runs the firmware package task after the playbook's standard host checks. [USB network firmware](wifi.md#install-usb-network-firmware) |
| Full play | Runs over ordinary key-authenticated SSH on port 22 over Tailscale. Set up Wi-Fi and enroll the host first. The play checks the firewall before starting the tailnet CUPS listener. [Deployment guide](deployment.md) |

Run syntax and inventory checks on the controller. Ansible `--check` is most
useful on an already provisioned Debian host because it skips installation and
device activation. Rollback, allowed and denied network paths, controller
replug, IPP printing and reboot recovery all need the
[hardware and runtime checks](deployment.md#first-release-checklist).

## Firewall

Tailnet grants control which identities can reach TCP 22 and 631. The appliance
firewall manages `table inet printbox`. The stock `nftables.service` must be
inactive and disabled because it can flush other tables. If a candidate
interrupts SSH, a host-local timer restores the previous appliance table after
two minutes. The playbook persists the candidate after verifying a fresh SSH
connection.

On boot, the loader tries the primary rules and a checked copy of the same last
verified policy. A minimal fallback permits SSH on the same paths and retains
the network traffic needed for recovery. Check `journalctl -b -u printbox-firewall`
for the ruleset loaded.

`printbox_ssh_ethernet_interfaces` lists wired interfaces that also accept SSH.
Use the device names reported by `ip -br link`. OpenSSH accepts keys and local
account passwords on those interfaces and on Tailscale. Ansible uses keys.
TCP 631 is available to loopback and authorized tailnet clients.

UDP 41641 is the default direct Tailscale transport port. Match
`printbox_tailscale_udp_port` to the local tailscaled port if it changed.
IPv6 IPP is opt-in with `printbox_ipp_ipv6`.

## Printing

| `printbox_printer_backend` | Configuration |
| --- | --- |
| `auto` | Default. Creates `letters` when a supported USB printer is attached. It retains queued jobs and updates the queue when one compatible replacement is connected. |
| `unmanaged` | Starts CUPS, leaves queues alone and disables ipp-usb. |
| `usb` | Uses the discovered native USB URI and its specific driver. |
| `ipp-usb` | Uses the discovered loopback IPP URI and model `everywhere`. |

Automatic setup supports IPP-over-USB printers and legacy USB printers with
an exact match among installed CUPS drivers. Plug in one printer at a time.
The service leaves manually configured `letters` queues alone. It installs
Debian's Brother laser, Epson ESC/P-R, Gutenprint, and HP driver packages.
The IPP-over-USB endpoints are loopback-only.

Use `printbox_printer_driver_packages` for any printer-specific Debian packages.
Set the media default after confirming the driver's supported `PageSize`
choices with `lpoptions -p letters -l`. For example, select `A4` if it
appears in the list.

## Management daemon

Enable `printbox_management_enabled` after attaching the flashed controller.
Ansible discovers a single board running firmware that identifies itself as
`Printbox-Controller`. Specify its USB serial only if multiple boards are
attached. Existing explicit selectors remain supported for earlier firmware.
The same controller can re-enumerate with a different ACM minor. The service uses
the CUPS, Tailscale and system D-Bus sockets. The four NetworkManager polkit
actions include system-wide profile modification. The daemon enforces the
configured Wi-Fi interface and recovery transaction rules.
[Management role variables](../ansible/roles/management/vars/main.yml)
