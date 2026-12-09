# Install saved Wi-Fi profiles

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Bootstrap the appliance first and keep a local console or working wired
connection available. Confirm that NetworkManager manages the Wi-Fi device.
For a new Vault file, run from the repository root.
[Deployment prerequisites](deployment.md#debian-and-primary-connectivity)

```sh
mkdir -p ansible/vault
uv run --locked ansible-vault create ansible/vault/wifi.yml
```

For an existing file, use
`uv run --locked ansible-vault edit ansible/vault/wifi.yml`. Git ignores
`ansible/vault/`. Enter the YAML in the Vault editor and replace the example
SSIDs and passwords with the actual values.

```yaml
printbox_wifi_profiles:
  - id: home
    ssid: "HOME_SSID"
    password: "REPLACE_HOME_PASSWORD"
    security: wpa2-personal
    priority: 100
  - id: emergency
    ssid: "PHONE_SSID"
    password: "REPLACE_PHONE_PASSWORD"
    security: wpa3-personal
    priority: 10
```

Give each profile a unique `id` and explicitly set `security` to
`wpa2-personal` or `wpa3-personal` to match that network. Optional `priority`
defaults to `0`. Optional `hidden` defaults to `false`. Set `hidden: true`
for a hidden SSID. A higher priority influences NetworkManager's next
autoconnect choice. A working connection can stay active at a lower priority.

## Apply and verify

Use the intended host in `--limit`. Supply only the profiles intended for
that host. Add `--ask-become-pass` if the SSH administrator has a sudo
password.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml --limit printbox1 --tags wifi -e printbox_bootstrap_only=true -e @ansible/vault/wifi.yml --ask-vault-pass
```

Ansible installs saved WPA2/WPA3 Personal profiles as root-owned
NetworkManager files with mode `0600`. It loads the profiles without forcing
reassociation. Check the saved and active connections from the appliance
console.

```sh
nmcli -f NAME,TYPE,AUTOCONNECT,AUTOCONNECT-PRIORITY connection show
nmcli connection show --active
nmcli device status
```

When ready to switch, use the console to activate the intended profile. Replace
`home` with the YAML `id` and `wlp2s0` with the device you want to test.

```sh
sudo nmcli connection up id 'Printbox home' ifname wlp2s0
```

Confirm the host gets an IP address. Test the emergency hotspot separately,
then turn it off and verify that home Wi-Fi returns.

### Update credentials

The play fails if an active managed profile differs from the rendered Vault
entry. Give updated credentials a different `id`, such as `home-2026`. Install
the new profile and verify it from the console before retiring the old one.
Leaving an entry out of the Vault list leaves its existing saved profile on
the appliance.

## USB network adapters

Vault-provisioned profiles and new portal profiles are adapter-independent. A
NetworkManager-managed USB Wi-Fi adapter can use a saved profile when Linux
supports it and the SSID is available. The display shows Wi-Fi from `printbox_wifi_interface`
when it has a usable IP address and falls back to another connected Wi-Fi
adapter when needed. Local scans and recovery use the configured interface.

For a portal profile created by older daemon code, find its UUID in
`nmcli -f NAME,UUID,TYPE connection show`. From the console, clear the binding
with `sudo nmcli connection modify uuid <UUID> connection.interface-name ''`.
Update `printbox_wifi_interface` and reapply the management role when moving
portal scans to a replacement adapter. Verify reconnection before retiring the
original adapter.

For a managed USB Ethernet adapter, NetworkManager normally auto-creates a
wired DHCP profile unless its settings suppress automatic creation. Before
relying on USB networking, test the adapter's chipset and firmware, verify
that Ethernet gets a usable DHCP lease, and test physical hotplug on the
appliance. [Hardware release checklist](deployment.md#first-release-checklist)

Provisioning creates a named NetworkManager profile for each configured wired
recovery interface. It requests DHCP and supports IPv4 link-local addressing
when DHCP is unavailable. Test the address and password recovery from the
actual wired segment. NetworkManager disables Wi-Fi powersave by default on
new associations unless a profile specifies its own setting.

### Install USB network firmware

The stock Debian 13 kernel supplies the supported USB networking drivers.
The Ansible networking role installs `firmware-realtek`, `firmware-mediatek`
and `firmware-ath9k-htc` through APT by default. Enable `non-free-firmware`
in the appliance's Trixie APT sources so those packages are available.

To run just the firmware installation on an existing appliance, use the
`network-firmware` tag from the repository root. Set `--limit` to the intended
host.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 --tags network-firmware
```

## Interactive nmcli fallback

At the console, start NetworkManager and replace the SSID and interface
placeholders. Enter the passwords at the prompts.

```sh
sudo systemctl enable --now NetworkManager
nmcli device status
sudo nmcli --ask device wifi connect 'HOME_SSID' name 'Home' ifname wlp2s0
sudo nmcli connection modify Home connection.autoconnect yes \
  connection.autoconnect-retries 0 connection.autoconnect-priority 100
sudo nmcli --ask device wifi connect 'PHONE_SSID' name 'Emergency' ifname wlp2s0
sudo nmcli connection modify Emergency connection.autoconnect yes \
  connection.autoconnect-retries 0 connection.autoconnect-priority 10
```

Use distinct profile names for additional phones. Turn off the hotspot after
testing and confirm the host returns to home Wi-Fi.
