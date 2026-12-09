# Printbox — Technical Design

![Diátaxis category: Explanation](https://img.shields.io/badge/Di%C3%A1taxis-Explanation-9a6700)
<!-- Diátaxis: https://diataxis.fr/ -->

- **Version:** 1.0 (proposed design)
- **Date:** 2026-12-08
- **Status:** Architecture selected; hardware and end-to-end acceptance tests pending.

## 1. Executive summary

Build a small, silent, always-on print appliance that lets remote users send letters directly to a printer on another network. A refurbished HP t430 thin client runs minimal Debian 13, CUPS, NetworkManager and Tailscale. The appliance connects to the local network over Wi-Fi. A LILYGO T-Display S3 provides a local status display, physical controls and an independent recovery Wi-Fi access point for updating the host’s wireless credentials.

The key architectural decision is to separate the **application plane** (Linux, printing and normal network connectivity) from the **local management plane** (ESP32 display, controls and provisioning portal). The host wireless card remains in client mode during normal operation and recovery, and can keep trying saved networks indefinitely. A router outage must not leave the appliance permanently stuck in provisioning mode.

An emergency phone Wi-Fi hotspot is the first fallback and requires no custom firmware. Bluetooth tethering is a secondary, optional fallback. No public inbound ports, cloud printing service, desktop environment, containers or cluster infrastructure are required.

The chosen printer model is intentionally out of scope: it has already been researched separately. Its actual USB interface and Linux print backend must be verified during integration.

## 2. Goals, requirements and non-goals

| ID | Requirement | Priority |
|---|---|---|
| R1 | Send letters from a remote computer using the normal print workflow | Must |
| R2 | Fit in a quiet space with no cooling fans or audible notifications | Must |
| R3 | Work over Wi-Fi where wired Ethernet is unavailable | Must |
| R4 | Restart unattended after AC power loss | Must |
| R5 | Recover automatically from temporary Wi-Fi outages of any duration, assuming hardware works and credentials remain valid | Must |
| R6 | Let a nontechnical family member enter new Wi-Fi credentials using a phone, without SSH | Must for final design |
| R7 | Permit remote maintenance over Tailscale without public exposure | Must |
| R8 | Show readable status and provide physical recovery controls | Must for final design |
| R9 | Avoid permanently losing previously working wireless profiles | Must |
| R10 | Wi-Fi 6 with mature Linux drivers | Desired; Wi-Fi 5 acceptable as tested fallback |
| R11 | Low storage writes and low maintenance burden | Desired |
| R12 | Rebuild from documented configuration and recovery media | Must |
| R13 | Keep private letters and credentials out of logs and unnecessary persistent storage | Must |

Non-goals: high throughput; general-purpose home server; Kubernetes; public printer access; native mobile application; guaranteed delivery confirmation from the physical paper output; fully independent hardware remote power control; designing or choosing a printer.

## 3. System architecture

```mermaid
flowchart TD
    Client[Remote Mac or PC] -->|IPP over encrypted tailnet| TS[Tailscale on Debian]
    TS --> CUPS[CUPS print queue]
    CUPS -->|USB| P[Local printer]
    subgraph Host[HP t430 / Debian 13]
      TS
      CUPS
      NM[NetworkManager + AX210]
      D[Appliance management daemon]
      B[BlueZ optional PAN]
      D --> NM
      D --> CUPS
      D --> TS
    end
    NM <-->|Wi-Fi client| R[Home router]
    NM -.->|Fallback Wi-Fi| H[Phone hotspot]
    B -.->|Optional Bluetooth tethering| H
    D <-->|USB CDC / JSONL| ESP[LILYGO T-Display S3]
    ESP <-->|Temporary WPA2 recovery AP| PHONE[Family phone browser]
```

Physical wiring: HP power adapter to wall; printer USB data cable to HP; short USB-A-to-C data cable from HP to LILYGO. LILYGO is USB-powered, with no battery. The printer has its own mains supply. Home router and printer remain separate devices. The HP stays in wireless station mode, with Ethernet available only as a temporary maintenance interface.

The ESP32 has an independent radio, but is **not full out-of-band management/IPMI**: it shares host power and depends on a functioning Linux daemon and USB path to apply credentials. It cannot hard-reset a frozen computer using the proposed USB connection alone.

### Key decisions

| Decision | Selected approach | Rationale / alternatives |
|---|---|---|
| Mini PC | HP t430, 4 GB RAM, ≥32 GB flash | Small, fanless, inexpensive. Dell Wyse 5070 / OptiPlex 3000 TC are larger alternatives. GMKtec G2/G3 have fans; MeLE Quieter and ECS LIVA Z3 are alternatives if HP unsuitable. |
| Wireless | Intel AX210NGW, retain original AC 9260 | Wi-Fi 6/6E, mature Linux driver; t430-specific compatibility unverified. |
| OS | Debian 13 amd64 minimal | Simple, stable, low footprint; Ubuntu LTS fallback. |
| Network | NetworkManager with saved profiles | D-Bus management, autonomous retries, no extra Netplan layer. |
| Print protocol | CUPS IPP over Tailscale | Standard OS print integration; no public port forwarding. |
| Management UI | LILYGO T-Display S3 non-touch, enclosed, no battery | Larger readable display than AtomS3R; two accessible buttons and separate wireless radio. |
| Provisioning | ESP32 temporary captive portal | Host Wi-Fi remains in client mode; no phone app. |
| Alternative provisioning | balena WiFi Connect on host | Viable fallback if custom firmware cannot be completed, but requires bounded AP lifetimes and retries. Not concurrently enabled in preferred design. |
| Remote operations | SSH + Ansible, systemd, APT | Familiar tools; minimal infrastructure. |
| Storage | ext4, limited logs, encrypted off-device backups | Internal flash is soldered; avoid unnecessary writes. |

## 4. Hardware and packing bill of materials

Prices are approximate USD planning allowances, not current quotes or confirmation of purchase. Printer and consumables excluded. Check parts on hand before ordering.

| Qty | Component | Specification / packing note | Budget |
|---:|---|---|---:|
| 1 | HP t430 | N4000 or N4020, 4 GB RAM, ≥32 GB embedded flash; factory Wi-Fi and antennas; unlocked BIOS | $45 |
| 1 | HP AC adapter | Genuine compatible 45 W adapter; 100–240 V input; match DC connector and output rating to unit | $11 |
| 1 | Intel AX210NGW | M.2 2230 PCIe/USB wireless module; not AX201/AX211 | $20 |
| 1 | LILYGO T-Display S3 | K204 black shell/no battery or equivalent non-touch enclosed variant; confirm SKU | $20 |
| 2 | USB-A to USB-C data cable | One short 30–50 cm cable plus spare; verify data and flashing | $10 |
| 1 | Printer USB cable | Usually USB-A to USB-B; verify printer's port and required length | $7 |
| 1 | Mains lead for the local outlet | Match actual adapter inlet (e.g. C5/C7 as appropriate), or use a certified plug adapter | $6 |
| 1 | HDMI cable | Temporary console using a TV/monitor; HP also has DisplayPort | $5 |
| 1 | Ethernet patch cable | Temporary setup or troubleshooting near router | $5 |
| 1 | USB installer drive | 64 GB; Debian installer and optional offline tools | $8 |
| 1 | Recovery drive | 128 GB; preferably reliable USB SSD or quality flash; separate from installer | $12+ |
| 1 | Factory wireless module | Original card in labeled antistatic bag | $0 |
| 1 | Precision tools | Torx T8, small Phillips, plastic spudger; check unit's screws | $15 |
| 1 | Removable mounting strips | Mount LILYGO without obstructing HP vents | $5 |
| 1 | Cable ties | Reusable hook-and-loop ties | $3 |
| 1 | Recovery instruction card | Large print, setup URL, support contact; QR code if suitable | $0 |
| 1 | USB keyboard | Bring or confirm available locally; optional mouse | On hand |
| 1 | Laptop for setup | SSH, firmware flashing, installer writing, offline source/binaries | On hand |
| | **Estimated subtotal** | Excludes optional equipment and tax/shipping | **$172+** |

Optional: external USB SSD for tested alternate boot ($30–80); travel router for temporary troubleshooting ($60–90); locally certified smart plug with physical override ($15–25; remote control depends on its own connectivity). Consider a surge-protected power strip and a spare compatible HP adapter. No UPS needed for first deployment unless local power is unreliable; do not assume a printer can use a small UPS safely.

### HP t430 details

- Passive cooling; approximately 135 × 135 × 32 mm (0.58 L).
- N4000/N4020 dual-core x86-64 processor; RAM and embedded flash not readily upgradeable. Confirm actual capacity with `free -h` and `lsblk`; some later configurations may have more flash.
- Three USB-A ports, USB-C, HDMI, DisplayPort, Gigabit Ethernet, external DC input. [HP specifications](https://h20195.www2.hp.com/v2/GetDocument.aspx?docname=4AA7-2899ENUC).
- Wireless was configuration-dependent. HP documents Intel AC 9260; earlier configurations may differ. Do not assume a bare unit has antennas or a wireless module.
- Estimated idle host draw 4–6 W, not measured. At 5 W, continuous use is 43.8 kWh/year, excluding printer, adapter losses not included in the measurement, and display if not measured together. Measure at the wall before deployment if desired.
- Inspect for dust, physical damage, BIOS password, flash errors and a reliable power adapter. Avoid mounting in bedding, enclosed drawers, or direct sun; maintain ventilation. Dim/disable nonessential LEDs if firmware permits.

### AX210 compatibility and verification

| Property | AC 9260 | AX210NGW |
|---|---|---|
| Wi-Fi | 5, 2.4/5 GHz | 6/6E, 2.4/5/6 GHz |
| Module | M.2 2230 | M.2 2230 |
| Wi-Fi bus | PCIe | PCIe |
| Bluetooth bus | USB | USB |
| Linux driver | iwlwifi | iwlwifi |
| Linux AP mode | Expected 2.4 GHz | Expected 2.4 GHz |
| t430 compatibility | Factory option | Inferred, not confirmed on actual unit |

Physical and interface matching makes the upgrade plausible, but BIOS acceptance, USB Bluetooth wiring and stable radio operation require testing. Independent teardown evidence suggests replaceable Wi-Fi and conventional PCIe; enumeration of a third-party card is not proof of working association. Do not purchase CNVio/CNVio2-only modules (AX201/AX211). Existing two antennas should be usable at 2.4/5 GHz; 6 GHz performance and local regulatory approval are not established. Treat 5 GHz Wi-Fi 6 as the target, not 6 GHz. Use radio channels permitted in the deployment country.

Install original module first and establish known-good baseline. Power off, unplug, use ESD precautions, disconnect tiny antenna connectors vertically, avoid cable strain, fit AX210 and reconnect MAIN/AUX. Test after cold boot and resume/reboot; retain original card. Reference: [Intel AX210 specs](https://www.intel.com/content/www/us/en/products/sku/204836/intel-wifi-6e-ax210-gig/specifications.html), [t430 teardown](https://www.parkytowers.me.uk/thin/hp/t430/), [Linux iwlwifi documentation](https://wireless.docs.kernel.org/en/latest/en/users/drivers/iwlwifi.html).

## 5. Base OS installation

Use the latest Debian 13 Trixie amd64 netinst media; 13.8 was released November 21, 2026. Debian 13 full support runs to August 2028, with LTS scheduled to June 2030, subject to package and architecture coverage. Download and verify installer checksums/signatures: [Debian netinst](https://www.debian.org/distrib/netinst), [release lifecycle](https://www.debian.org/releases/trixie/), [13.8 announcement](https://www.debian.org/News/2026/20261121).

Install using temporary wired network or tested Wi-Fi. UEFI, Secure Boot if supported and working, ext4 single root filesystem plus EFI, no desktop, SSH server and standard system utilities. Use a hostname such as `printbox1`, enable NTP, and set the timezone in the private inventory if the site needs a value other than `Etc/UTC`. Use a named non-root administrator with SSH keys. BIOS AC recovery set to Power On (verify exact menu and behavior); disable automatic sleep, hibernation and lid-like power policies. Check boot order and USB recovery boot. Do not enable unattended boot requiring a passphrase: conventional full-disk encryption is deliberately not chosen for availability; this leaves physical access to the flash as a confidentiality risk. A TPM-based solution would need separate testing and threat assessment.

APT sources should include `main` and `non-free-firmware` for trixie, trixie-updates, trixie-security, as appropriate; use the release codename rather than `stable` to avoid unexpected major upgrades. Example packages (review versions and dependencies on target):

```sh
sudo apt update
sudo apt full-upgrade
sudo apt install network-manager firmware-iwlwifi intel-microcode \
  bluez iw rfkill pciutils usbutils openssh-server \
  cups cups-client cups-filters ipp-usb \
  python3 python3-venv python3-serial python3-dbus python3-gi \
  unattended-upgrades nftables curl ca-certificates sudo
```

`ipp-usb` is conditional: enable it only if appropriate for the selected printer; it may claim a USB interface needed by a legacy backend. Add printer-specific packages only as needed. D-Bus client choice may be `python3-dbus`/GLib or another pinned library, not multiple competing implementations. No desktop, Docker or Kubernetes. Install Tailscale separately using its official Debian instructions in §7.

Debian installer networking may be configured through ifupdown. Before handing interfaces to NetworkManager, inspect `/etc/network/interfaces`, its included files, NetworkManager device management state, and any systemd-networkd configuration. Remove/disable conflicting management only from a local console; preserve loopback. Ensure NetworkManager owns the Wi-Fi device, do not blindly restart networking over the only SSH session.

```sh
sudo systemctl enable --now NetworkManager
nmcli device status
lspci -nnk
lsusb
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS
sudo journalctl -k -b | grep -Ei 'iwlwifi|firmware|mmc|bluetooth'
iw dev
# Replace interface with actual name:
iw dev wlp2s0 link
bluetoothctl list
rfkill list
```

An AX210 typically enumerates as PCI ID `8086:2725`; confirm actual device, firmware loaded, Bluetooth controller exists, Wi-Fi association, negotiated `HE-MCS` on suitable AP, sustained traffic and reconnection. Record hardware/BIOS/kernel/firmware versions in deployment inventory. If AX210 fails, revert to factory module and proceed rather than risk deployment.

## 6. Networking and recovery design

### 6.1 NetworkManager profiles

Create persistent system-wide profiles for the home network and available emergency phone hotspots. Actual names and passphrases remain private. Configure home priority 100, emergency Wi-Fi hotspot priority 10, retries unlimited, DHCP, and a predictable route preference if multiple interfaces are active.

```sh
# Run interactively, locally; password should not be put in shell history.
nmcli --ask device wifi connect 'HOME_SSID' name 'Home' ifname wlp2s0
nmcli connection modify Home connection.autoconnect yes \
  connection.autoconnect-retries 0 connection.autoconnect-priority 100
# Create recovery hotspot profile when phone hotspot is visible:
nmcli --ask device wifi connect 'PHONE_SSID' name 'Emergency-Phone' ifname wlp2s0
nmcli connection modify Emergency-Phone connection.autoconnect yes \
  connection.autoconnect-retries 0 connection.autoconnect-priority 10
```

NetworkManager priority controls selection among candidate profiles, not guaranteed preemption of an already active hotspot. Turn the phone hotspot off after home Wi-Fi is restored, or explicitly switch using a rollback mechanism. iPhones may require opening Personal Hotspot settings and enabling Allow Others to Join; test actual devices. A phone hotspot may have no cellular internet or may time out. Do not treat it as guaranteed connectivity.

Reference: [NetworkManager profile settings](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nm-settings-nmcli.html).

### 6.2 Host state model (preferred: separate ESP32 radio)

The management daemon observes NetworkManager over D-Bus. NetworkManager owns ordinary client association/retry. The daemon never starts a host AP in this design. Keep independent health dimensions rather than interpreting every failure as wrong credentials:

| Dimension | Values / evidence |
|---|---|
| Wi-Fi | disconnected, activating, associated, IP-ready; NM device and active connection, SSID, signal |
| Internet | unknown, reachable, degraded; bounded connectivity probe if used |
| Tailnet | stopped, needs authentication, running, peer reachable/unknown; local daemon status, optional known peer probe |
| Printing | unknown, idle, processing, stopped, attention; CUPS/IPP state and reasons |
| ESP32 link | present, absent, stale; serial heartbeat |
| Provisioning | closed, open, validating, succeeded, failed; separate from network status |

`tailscale status --json` reports local backend state. Display “Tailscale running” vs “remote reachable” separately, and use an external probe for true end-to-end availability. Similarly, CUPS job completion does not prove ink/toner physically reached paper.

```mermaid
stateDiagram-v2
    [*] --> Reconnecting
    Reconnecting --> Connected: saved network gets IP
    Connected --> Reconnecting: link or IP lost
    Reconnecting --> Reconnecting: retry indefinitely
    Reconnecting --> SetupAvailable: offline grace elapsed (display prompt)
    SetupAvailable --> Connected: known network returns
    SetupAvailable --> Validating: user submits candidate via ESP32
    Connected --> Validating: user explicitly requests change
    Validating --> Connected: candidate committed or old profile restored
    Validating --> SetupAvailable: failure and no known profile active
```

The provisioning portal state machine is orthogonal: `CLOSED → OPEN → SUBMITTING → SUCCESS/CLOSED` or `SUBMITTING → OPEN` on failure. Opening the portal does not disconnect the host. Only submitting a candidate may briefly interrupt the single host radio's existing association. If home Wi-Fi returns during setup, host recovers automatically; close an idle portal, but let an explicitly initiated session finish or expire.

Suggested timings (configurable, not experimentally tuned):

| Setting | Initial value |
|---|---|
| Host startup/reconnect grace before prompting | 5 min |
| Status refresh / serial heartbeat | 2 s |
| ESP32 missing-host warning | 15 s |
| Physical setup hold | 3 s, trigger on release |
| Portal inactivity timeout | 5 min |
| Absolute portal session lifetime | 15 min |
| Candidate activation + IP readiness | 60–90 s |
| Transaction rollback deadline | 120 s, allowing cleanup |
| Screen auto-dim/off | 30 s |

Prefer portal activation by physical button. After five minutes offline, display an instruction to hold the setup button; do not automatically expose a credential entry surface indefinitely. Optional automatic portal windows can be considered later if secured and tested. If only internet, DNS or Tailscale is down but Wi-Fi association remains valid, do not initiate Wi-Fi provisioning. If DHCP fails, report separately and retry; a local router problem is not necessarily wrong credentials. No terminal failure state for ordinary reconnects.

### 6.3 Credential change transaction

1. User holds setup button and joins ESP32 AP; host continues its normal retries.
2. Host scans nearby SSIDs using NetworkManager; list display names plus security/signal; permit manual entry for hidden networks. Do not trust AP names as HTML; escape them. Initial support: WPA2/WPA3 Personal where hardware and NM support it; no enterprise/captive-portal home networks in v1.
3. User submits selected SSID, password and optional hidden/security flags. ESP32 forwards over USB only within active authorized session. Do not store password in ESP32 NVS, logs or debug traces.
4. Host creates a distinct candidate profile with unique UUID and `autoconnect=no`; never overwrite known-good profile in place. Save old active profile ID. Serialize operations; allow only one credential transaction at a time.
5. Optionally create a NetworkManager checkpoint with rollback deadline (validate version/behavior). Attempt candidate activation with bounded timeout. Require correct SSID association and usable DHCP address, default route as appropriate; optionally probe gateway and internet. An ISP outage must not cause otherwise valid Wi-Fi credentials to be discarded; distinguish local success from remote reachability.
6. On success, make profile persistent/autoconnect enabled with intended priority; resolve old same-SSID profile priority carefully and keep an explicitly designated previous known-good profile (disable automatic attempts on obsolete credentials after success if necessary). Destroy/commit checkpoint. Report result with request ID.
7. On failure or cancellation, deactivate/remove only the candidate, roll back checkpoint if used, restore prior state and let NetworkManager retry. If old network unavailable, remain in client retry while portal accepts another attempt.
8. On daemon restart or power loss, reconcile pending transaction journal, remove abandoned candidate profiles, restore safe auto-connect policy. Persist metadata only (profile UUID, phase), not password. For strongest crash consistency, test ordering of profile writes, checkpoint destruction and journal updates.

Use NM D-Bus `AddAndActivateConnection2` / `ActivateConnection` / settings APIs and checkpoint APIs as applicable to installed version. Use explicit UUIDs; do not parse localized human-readable CLI output in production. Use `CLOCK_MONOTONIC` for deadlines. Avoid executing shell commands containing untrusted SSID/passphrase. Never pass passwords on command line or use `nmcli --show-secrets` in logs. Reference: [NM D-Bus API](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.html).

### 6.4 Alternative: balena WiFi Connect on the host

[balena WiFi Connect](https://github.com/balena-os/wifi-connect) creates a temporary captive portal through NetworkManager. Both Intel modules are expected to support Linux 2.4 GHz AP mode, but AP operation is not validated on this unit. Intel's Linux driver documentation describes restrictions on higher-frequency AP operation. Check `iw list` for `AP` and actual regulatory/channel support. From local console only:

```sh
sudo nmcli device wifi hotspot ifname wlp2s0 con-name recovery-test \
  ssid Printer-Setup-Test band bg channel 6 password 'TemporaryTestOnly123'
# Verify phone association, then remove temporary profile:
sudo nmcli connection down recovery-test
sudo nmcli connection delete recovery-test
```

Do not use host AP mode alongside the preferred ESP32 portal. If adopted as interim fallback, configure a unique WPA2 portal password and test WiFi Connect release flags. Example `wifi-connect --activity-timeout 300` (verify with `--help`); default unlimited activity timeout must not be relied upon. Supervising state machine:

```text
CONNECTED -> RECONNECTING (5 min grace) -> AP (max 5 min idle, 15 min absolute)
AP exits -> clean up AP connection -> CLIENT RETRY (60 s minimum)
CLIENT RETRY succeeds -> CONNECTED; otherwise repeat AP/CLIENT RETRY forever
```

On every exit including crash, restore normal auto-connect and remove only the recovery AP profile; perform boot-time cleanup. Do not assume inactivity timeout alone releases all NM state or that HTTP polling won't extend it. A temporary outage should self-heal in the next client window; longer outages are allowed to cycle forever. This alternative is more complex and can interrupt emergency hotspot access, which is why the separate radio is preferred.

### 6.5 Bluetooth and temporary Ethernet

AX210 Bluetooth is exposed via USB, managed by BlueZ/`btusb`. It can operate alongside Wi-Fi in principle; shared hardware and radio coexistence mean it is not fully independent. BLE credential provisioning is possible but requires a GATT service and compatible mobile client; iOS Safari does not provide general Web Bluetooth support. Defer BLE until a compelling need arises.

Bluetooth PAN tethering may give remote SSH via an authorized phone without disrupting Wi-Fi retries. Pair with `bluetoothctl` in person, trust only approved devices, stop discoverability after pairing. Example profile (verify on actual phone):

```sh
nmcli connection add type bluetooth con-name Emergency-Bluetooth \
  bluetooth.type panu bluetooth.bdaddr "$PHONE_MAC" \
  connection.autoconnect yes
```

Test IP and default routes, set higher route metric than home Wi-Fi for IPv4 and IPv6, verify Tailscale works over PAN. Phone OS, tethering settings, carrier and pairing persistence may prevent auto-connect. Do not depend on PAN for launch. A known phone Wi-Fi hotspot is the simpler fallback. In person, temporary Ethernet at the router or local HDMI/keyboard remain available.

## 7. Tailnet and remote printing

### 7.1 Tailscale enrollment

Install Tailscale from the [official Debian package repository](https://tailscale.com/kb/1031/install-linux) following the instructions for Trixie. Enable `tailscaled` and enroll in the existing personal tailnet. Use a one-time tagged enrollment key, or authenticate interactively and assign a dedicated device tag. Do not place reusable auth keys in a Git repository, shell history, image or logs.

```sh
sudo systemctl enable --now tailscaled
sudo tailscale up --hostname=printbox1 --advertise-tags=tag:printserver
sudo tailscale status
sudo tailscale ip -4
```

The tag must be defined and the enrolling identity authorized. Tagged devices have key expiry disabled by default on initial tagged authentication; verify this in the admin console rather than assuming. Ensure tailnet policy allows only designated identities to reach the machine. Do not advertise routes, act as an exit node or enable Funnel. Enable MagicDNS if useful; record the full tailnet hostname and address. Validate site connectivity and relay fallback in person; availability of a relay or direct peer-to-peer link is not guaranteed, and this design does not depend on a particular relay location.

Illustrative policy fragment using grants (merge into existing tailnet policy, replacing placeholder identities; **remove any broader rules that would defeat these restrictions**):

```json
{
  "groups": {
    "group:print-operators": ["operator@example.com"],
    "group:print-admins": ["operator@example.com"]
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

Use ordinary OpenSSH on port 22. Ansible connects by key. Administrators can use keys or local account passwords over Tailscale and configured wired recovery interfaces. Disable root login and test both authentication methods from the intended networks. Test unauthorized access from the household Wi-Fi.

Use host firewall defense in depth. Permit inbound IPP TCP 631 and SSH TCP 22 on `tailscale0` only, plus loopback and necessary established/related and network infrastructure traffic (DHCP, IPv6 neighbor discovery etc. as appropriate). Deny these services on household Wi-Fi/Ethernet by default. Integrate rules with Tailscale-managed netfilter chains; do not blindly flush nftables or apply a default-drop policy remotely without rollback. Allow Tailscale's normal outbound traffic and direct peer transport where appropriate. No router forwarding. References: [grants](https://tailscale.com/kb/1324/grants), [device key expiry](https://tailscale.com/kb/1028/key-expiry), [tagged devices](https://tailscale.com/kb/1068/tags).

### 7.2 Printer setup and CUPS

Install and enable CUPS. Select driverless IPP-over-USB if the printer supports it, otherwise use its appropriate native CUPS backend and driver. If `ipp-usb` exposes a local IPP endpoint, use that actual endpoint rather than inventing a `usb://` URI. Avoid running competing backends that claim the same USB interface.

```sh
sudo systemctl enable --now cups
lpinfo -v
lpinfo -m
lpstat -t
# Example only, after discovering a suitable driverless IPP URI:
sudo lpadmin -p letters -E -v 'ACTUAL_DISCOVERED_IPP_URI' -m everywhere
sudo lpadmin -p letters -o printer-is-shared=true \
  -o printer-error-policy=retry-job
sudo lpadmin -d letters
# Set A4 if supported; inspect available options first.
lpoptions -p letters -l
sudo lpadmin -p letters -o media-default=A4
```

This example uses A4. Set the default to match the paper loaded. Configure duplex if desired and supported. For a legacy USB printer, replace the `-m everywhere` invocation with the supported driver; `everywhere` requires an IPP-capable endpoint.

CUPS must listen on the tailnet path. Binding to the specific Tailscale IP can fail on cold boot if that address is not yet assigned, so prefer a listener with carefully enforced CUPS and host firewall restrictions. Use `cupsctl --share-printers` as a starting point only; verify it permits access from tailnet peers and does not unintentionally allow LAN printing. Avoid `--remote-admin` and indiscriminate `--remote-any`. Example edits to the packaged `/etc/cups/cupsd.conf` (merge into the actual configuration; preserve packaged policies, Unix socket and administrative protections):

```apache
Port 631
Browsing No
WebInterface No
DefaultShared No
DefaultPaperSize A4
PreserveJobFiles No
PreserveJobHistory 86400
MaxJobs 50
ErrorPolicy retry-job
JobRetryInterval 60
JobRetryLimit 10

<Location />
  Order deny,allow
  Deny from all
  Allow from localhost
  Allow from 100.64.0.0/10
</Location>
```

This is an illustrative IPv4 tailnet allow range, not an identity-based authorization mechanism. It includes all addresses in the shared CGNAT range; use host interface filtering and tailnet policy as the actual boundary, and preferably narrow allowed addresses where practical. Do not expose CUPS administration through the root location: retain restrictive `/admin`, `/admin/conf` and `/admin/log` locations and default authenticated admin policies. If using IPv6, add only the intended tailnet IPv6 access after testing. CUPS version-specific directives, print operation policies and job retry semantics must be validated locally. A finite retry limit prevents an indefinitely broken job blocking the queue; alert and manually requeue as needed. Do not promise exactly-once printing: retry following USB or printer failure may duplicate pages. Do not automatically resubmit an ambiguous remote job.

```sh
sudo cupsd -t
sudo systemctl restart cups
lpstat -t
# Local harmless test page:
lp -d letters /path/to/test.pdf
```

Reference: [CUPS server configuration](https://openprinting.github.io/cups/doc/man-cupsd.conf.html), [printer sharing](https://openprinting.github.io/cups/doc/sharing.html), [lpadmin](https://openprinting.github.io/cups/doc/man-lpadmin.html).

### 7.3 Printing from a remote network

Ensure Tailscale is connected on the sending computer. On macOS, add a printer via System Settings > Printers & Scanners > Add Printer > IP. Use IPP, the host name or Tailscale address, and queue path `printers/letters`. Try driverless IPP/AirPrint if the shared queue advertises it; otherwise use the appropriate client selection. Bonjour/mDNS discovery does not need to work across the tailnet: configure the URI manually.

```text
ipp://printbox1.<tailnet-name>.ts.net:631/printers/letters
```

A short MagicDNS name may also work. Use IPPS if configured with certificate validation; ordinary IPP carried exclusively over Tailscale is already encrypted between the peers. CUPS authentication may require TLS depending on the operation. Test from an external network, both from a GUI application and with a command-line IPP client. The host queue is unavailable while the host itself is offline: retain source PDF locally until confirmed accepted; if remote submit fails, inspect job state before resubmitting.

## 8. LILYGO firmware and local UX

### 8.1 Hardware

Standard non-touch T-Display S3, ESP32-S3, 1.9-inch ST7789V 170 × 320 color LCD (landscape 320 × 170), enclosed roughly 70 × 32 × 21 mm, 2.4 GHz Wi-Fi and BLE, native USB CDC, two programmable buttons plus hardware reset. No battery. Manufacturer specifies USB-A-to-C USB 2.0 cable. Confirm enclosure fit and exposed controls.

GPIO mapping from the [vendor repository](https://github.com/Xinyuan-LilyGO/T-Display-S3): GPIO0 BOOT button (also boot strapping), GPIO14 user button, GPIO38 backlight, GPIO15 display/peripheral power control. Do not hold BOOT during reset unless intentionally flashing. Verify active polarity and button placement on actual enclosure. Use GPIO14 as the primary long-hold recovery button, reserving GPIO0 for a noncritical short-press status action. References: [product](https://lilygo.cc/products/t-display-s3), [board documentation](https://wiki.lilygo.cc/products/t-display-series/t-display-s3/), [ESP-IDF display examples](https://github.com/Xinyuan-LilyGO/LilyGo-Display-IDF).

### 8.2 Screen and buttons

Optimize for elderly readers: large, high-contrast text; use words and icons rather than color alone; scroll or truncate long SSIDs clearly, never render passwords in ordinary status. No sound, flashing LEDs, or bright always-on display. Backlight off after 30 seconds of inactivity. Press either button to wake; a wake press alone must not trigger destructive behavior.

```text
+--------------------------------------+
|  ✓ READY TO PRINT                    |
|                                      |
|  Wi-Fi: Example-Home                 |
|  Remote access: running              |
|  Printer: ready                      |
|                                      |
|  Hold SETUP to change Wi-Fi          |
+--------------------------------------+
```

| State | Main message | Secondary message |
|---|---|---|
| Ready | READY TO PRINT | Wi-Fi name; printer ready; tailnet status |
| Connecting | RECONNECTING | Trying saved Wi-Fi; please wait |
| Extended link failure | WI-FI OFFLINE | Hold SETUP to configure Wi-Fi |
| Portal active | WI-FI SETUP | Join setup network; show session password / QR and URL |
| Candidate pending | CHECKING WI-FI | Please wait; do not unplug |
| Candidate failed | COULD NOT CONNECT | Check password; try again |
| ISP/Tailscale issue | REMOTE ACCESS OFFLINE | Wi-Fi connected; checking connection |
| Printer unavailable | CHECK PRINTER | Paper, USB or printer error as known |
| No host heartbeat | COMPUTER NOT RESPONDING | Check power; if needed power-cycle PC |

The ESP32 may provide a QR for Wi-Fi association and a separate QR for the setup URL, if rendered at adequate size and scanned successfully; retain a human-readable fallback. Never expose the household Wi-Fi password on screen. Show setup AP credentials only during a physically initiated session.

| Physical input | Behavior |
|---|---|
| Short press | Wake screen; cycle status details if already awake |
| Hold SETUP for 3 seconds and release | Open or refresh setup portal; preserve saved profiles |
| Hold SETUP for 10 seconds and release | Optional graceful host reboot; countdown and explicit confirmation recommended |
| Hardware reset | Reset ESP32 only, not Linux |

Use debouncing and trigger exactly one action on release according to hold duration; a 10-second hold must not first fire a 3-second action. Disable remote reboot via HTTP provisioning API. Prefer shipping v1 without the reboot gesture unless confirmation and authorization are implemented. No factory reset/credential deletion gesture. A host freeze requires physical power cycle; the USB peripheral cannot cut host power.

### 8.3 Captive portal

Build with ESP-IDF using board display support, native USB CDC, Wi-Fi SoftAP, DHCP, DNS and HTTP server. PlatformIO/Arduino is an acceptable development alternative; pin firmware toolchain and libraries. Use ESP32 radio exclusively for local setup (not a bridge or router). It does not join the household network or retain its credentials. Example portal IP `192.168.4.1`; SSID `Printer-Setup-XXXX` with device suffix. Configure WPA2-Personal with a strong random per-session password displayed on screen; use legally permitted 2.4 GHz channel. No unauthenticated/open AP. Use hardware RNG, bounded session lifetime, one active configuration transaction, connection/client limits, request rate/size limits, same-origin checks, CSRF protection and session nonce. Do not route traffic to host or internet. Turn off SoftAP and BLE when not in use.

Local DNS may resolve requests to portal and HTTP captive detection may open it automatically. HTTPS probes cannot be transparently redirected without certificate errors. The fallback is a manual browser visit to `http://192.168.4.1/`. Instruct users to stay connected despite “No internet” prompts. Test iOS and Android; captive assistant behavior varies. WPA2 and physical access limit exposure, but plain HTTP does not add end-to-end TLS or protect against all malicious associated clients. Do not label the portal as strong cryptographic provisioning; use a unique session key, minimize window and avoid shared devices. A future authenticated encrypted provisioning scheme (e.g. Espressif security framework with compatible client) could strengthen this if needed. References: [ESP-IDF provisioning](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/provisioning/provisioning.html), [HTTP server](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/protocols/esp_http_server.html).

Page behavior: show host connection state and scan results supplied over serial; manual SSID entry; password field with reveal toggle; submit; show pending/result; allow retry after failure; close after success delay or absolute expiry. Do not accept credentials when host heartbeat missing; clearly explain that restarting the PC may be necessary. No third-party CSS/JS, cloud dependencies or telemetry. Serve bundled HTML/CSS/JS from firmware flash; allow operation fully offline.

## 9. Host–controller serial protocol

Use newline-delimited UTF-8 JSON over USB CDC; baud nominal 115200 if required by library (native USB CDC throughput is independent of UART baud). Protocol version 1. Establish stable device mapping via `/dev/serial/by-id/` if exposed; otherwise use verified VID/PID, serial or fixed physical USB path with a udev symlink. Do not open arbitrary ACM devices. Account for ModemManager probing if installed. No shell tunnel or arbitrary command execution. Limit messages to 4096 bytes, cap buffers, reject invalid UTF-8/schema/version, escape display text, enforce per-message deadlines. Use request IDs and deduplicate commands during a boot/session. Handle disconnection, USB re-enumeration and partial lines.

Examples (each object is one line; SSIDs, IDs and secrets below are placeholders, never production values):

```json
{"v":1,"type":"hello","role":"controller","firmware":"1.0.0","boot_id":"esp-42"}
{"v":1,"type":"hello","role":"host","software":"1.0.0","boot_id":"host-10"}
{"v":1,"type":"status","seq":51,"wifi":{"state":"ip_ready","ssid":"Example-Home","rssi_dbm":-54},"internet":"unknown","tailscale":{"state":"running","peer":"unknown"},"printer":{"state":"idle","queue_depth":0},"provisioning":"closed"}
{"v":1,"type":"setup_open","id":"req-1","session":"opaque-nonce","source":"physical_button"}
{"v":1,"type":"scan_request","id":"req-2","session":"opaque-nonce"}
{"v":1,"type":"scan_result","id":"req-2","networks":[{"ssid":"Example-Home","security":"wpa2-personal","signal":82}]}
{"v":1,"type":"credentials_submit","id":"req-3","session":"opaque-nonce","ssid":"NEW_SSID","password":"PLACEHOLDER_ONLY","security":"wpa2-personal","hidden":false}
{"v":1,"type":"credentials_result","id":"req-3","result":"accepted","internet":"unknown"}
{"v":1,"type":"setup_close","session":"opaque-nonce","reason":"success"}
{"v":1,"type":"reboot_request","id":"req-4","source":"physical_button","confirmed":true}
```

Status messages every two seconds also serve as heartbeat; after 15 seconds without valid status show host stale and stop accepting new credential submissions. Firmware should boot and update display even before Linux opens USB; never block forever waiting for USB serial. Host sends full state after handshake, not only deltas. On either boot ID change, close stale sessions, reconcile transaction state and require fresh confirmation. Use monotonic clocks locally, not timestamps synchronized between devices.

USB serial is a trusted physical boundary in this design, not authenticated encryption. A physically attached malicious USB device could forge messages; restrict trusted device path and the host daemon's privileges, and consider challenge-response with a per-device secret if physical attacker risk matters. No passwords in serial debug output, exception traces, packet dumps or metrics. Ensure firmware UART/CDC diagnostic logs cannot accidentally echo protocol payloads. The protocol examples specify a contract, not code that has been implemented or tested.

## 10. Host appliance daemon

Python 3.13 on Debian 13. Use NetworkManager D-Bus subscriptions for device/profile events, a bounded async serial reader/writer, CUPS IPP queries, and Tailscale local status. Separate independent state monitoring from credential mutation. Avoid repeated heavyweight shell commands at heartbeat frequency; sample printer and tailnet state every 10–30 seconds and refresh on meaningful changes. Do not block USB heartbeat while a long-running NM activation is in progress.

Suggested modules:

| Module | Responsibility |
|---|---|
| `main.py` | Lifecycle, configuration, dependency wiring |
| `networking.py` | NM D-Bus adapter, profile transactions, scan and rollback |
| `state.py` | Pure state reducer / health aggregation |
| `serial_protocol.py` | Framing, schema, handshake, sessions, idempotency |
| `provisioning.py` | Session authorization, candidate lifecycle, recovery journal |
| `printing.py` | CUPS queue/printer status, no document content |
| `tailnet.py` | Tailscale status and optional peer reachability |
| `power.py` | Narrow validated graceful reboot request, if enabled |
| `tests/` | Fake NM/serial/CUPS/Tailscale adapters, injectable monotonic clock |

Use a dedicated service account `print-appliance`; access to serial device via dedicated udev group, read-only status access where possible, tightly scoped polkit or a small privileged helper for NetworkManager profile changes and reboot. Do not give the whole daemon unrestricted passwordless sudo. Choose system-wide NM credentials with appropriate system-agent ownership/secret flags; restrict keyfiles to root. A privileged helper must validate session, SSID length, allowed security methods, command type and bounded parameters, never evaluate arbitrary command strings. Ensure D-Bus permissions actually work from the service account. Store nonsecret config in `/etc/print-appliance/config.toml` and transaction metadata in `/var/lib/print-appliance/`.

Illustrative systemd unit (adjust paths, permissions and actual helper integration; not a ready-to-run implementation):

```ini
[Unit]
Description=Printbox management daemon
Wants=NetworkManager.service cups.service tailscaled.service
After=NetworkManager.service cups.service tailscaled.service
StartLimitIntervalSec=0

[Service]
Type=simple
User=print-appliance
Group=print-appliance
SupplementaryGroups=print-appliance-serial
ExecStart=/opt/print-appliance/venv/bin/python -m appliance.main
Restart=always
RestartSec=5s
StateDirectory=print-appliance
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
UMask=0077

[Install]
WantedBy=multi-user.target
```

Do not require `network-online.target` to start; the daemon must work offline. Add `WatchdogSec` only after implementing actual systemd notification heartbeat and ensuring detection of an event-loop hang. Do not use `PrivateDevices=yes` without explicitly arranging serial access. Run `systemd-analyze security` and test restrictions. Confirm daemon and ESP32 recover independently after either crashes. Keep privileged helpers separate from the unprivileged unit if needed. NetworkManager must keep operating even when management service is dead.

## 11. Storage, security and maintenance

### 11.1 Storage and uptime

The embedded flash is the likely long-term serviceability constraint. Keep ext4 journaling; use `noatime` if appropriate. Consider zram instead of sustained disk swap; verify actual swap configuration, preserve enough memory for large print jobs, and avoid excessive complexity. Use discard/TRIM only if the eMMC and kernel advertise support; verify with `lsblk -D`. Set conservative queue limits, monitor disk capacity, avoid writing periodic status to disk, and clean obsolete APT caches. Keep at least 20% free. Expected memory footprint roughly 0.5–1 GB idle and several GB installed OS; these are estimates, not measurements. Nominal 32 GB flash is approximately 29.8 GiB before partitioning.

`/etc/systemd/journald.conf.d/storage.conf`:

```ini
[Journal]
SystemMaxUse=100M
SystemMaxFileSize=16M
MaxRetentionSec=14day
```

Use persistent bounded logs if needed for debugging. Configure CUPS log rotation and normal log level; avoid debug-level protocol dumps. Keep print documents only until processing/retry completes; disable post-completion file retention, minimize history, and test actual cleanup. A queued job necessarily persists until printed or canceled. File deletion on flash is not guaranteed secure erasure. Do not back up spool data or unnecessary job metadata.

### 11.2 Security model

Threats: unintended LAN printer access; stolen tailnet credentials; physical flash access; rogue device joining recovery AP; accidental logging of letters/passwords; malicious SSID/web input; bad update or configuration locking out remote admin. Mitigations: least privilege and network ACLs, SSH keys, tailnet MFA/identity protections, no public listener, secured short-lived physical setup, strict input validation, bounded queues, rollback, encrypted backups, and physical placement. Full disk encryption is not enabled in v1 because unattended power restoration is more important; explicitly accept physical confidentiality trade-off. Treat local family members as trusted physical operators, not full system admins. Never expose ordinary admin commands through the portal.

### 11.3 Updates and backup

Enable unattended Debian security updates, with automatic reboot disabled. Check configured allowed origins and dry-run unattended-upgrade. Plan kernel, firmware, NetworkManager, CUPS and Tailscale upgrades when family is available; retain at least one previous working kernel where space permits. Avoid unattended major release upgrades; revisit well before support ends. Avoid auto firmware upgrades without a known-good rollback mechanism. Prefer UPS/physical maintenance over attempting BIOS updates remotely without supervision.

Keep configuration and firmware sources in Git; encrypted secrets separately (e.g. Ansible Vault or SOPS). Back up `/etc` selectively, CUPS queue configuration excluding private jobs, daemon config and deployment inventory; NetworkManager profiles contain credentials and require encryption. Tailscale state contains node identity/private keys: do not clone it onto a second machine or store in ordinary backups; re-enroll replacement devices and revoke obsolete identity. Protect SSH host keys, decide explicitly whether to restore or rotate. Store encrypted backups off-device and test restoration. Create tested bootable USB recovery media; protect any image containing Wi-Fi secrets, SSH keys or Tailscale identity. Prefer fresh enrollment on replacement hardware. Keep a known-good ESP32 binary, flash instructions and cable.

### 11.4 Monitoring

Optionally use an always-on tailnet host on another network to check `tailscale ping`, TCP 631/IPP printer status and TCP 22 at intervals. Alert operator after 10–15 minutes unavailable; suppress duplicates and distinguish router/ISP outage from printer fault where possible. Poll disk utilization and last successful backup; alert if >80% used or backups stale. Track reboot time, package version and health state; do not export SSIDs/passwords/document names unnecessarily. A local watchdog can restart services, but remote checks are essential for true end-to-end availability. No automatic aggressive reboot loop in response to loss of network. Hardware watchdog support is unverified on t430; add only after local tests.

## 12. Repository and provisioning

```text
printbox/
├── README.md
├── docs/
│   ├── design.md
│   ├── deployment.md
│   ├── operations.md
│   └── family-recovery.md
├── ansible/
│   ├── playbook.yml
│   ├── inventory.example.yml
│   ├── group_vars/
│   └── roles/
│       ├── base/
│       ├── networking/
│       ├── tailscale/
│       ├── printing/
│       ├── firewall/
│       └── management/
├── daemon/
│   ├── pyproject.toml
│   ├── appliance/
│   └── tests/
├── firmware/
│   └── lilygo/
│       ├── main/
│       ├── components/
│       ├── web/
│       └── sdkconfig.defaults
├── protocol/
│   ├── schema.json
│   └── fixtures/
├── systemd/
├── recovery/
│   └── README.md
└── .gitignore
```

Ansible is run from a trusted workstation over ordinary SSH through Tailscale. Use idempotent tasks, check mode where meaningful, handlers for service reloads, serial rollout to one device, config validation (`cupsd -t`, firewall syntax, systemd verification) before activation. Network/firewall changes require explicit rollback strategy; never overwrite the active Wi-Fi profile remotely without preserving an escape path. Pin dependencies and firmware versions; test repeat provisioning. Do not commit real passwords, auth keys, backup images, private letters, or identifying logs. Store current deployment inventory and tested baseline.

## 13. Implementation phases and release gates

### Phase A — Minimum viable appliance

1. Inspect HP hardware and BIOS; boot stock Wi-Fi card.
2. Install Debian 13 minimal, update, set correct time, configure automatic power recovery.
3. Test AX210 if available; revert to original if not reliable.
4. Configure home-equivalent Wi-Fi, preconfigure emergency phone hotspot, test switching.
5. Install Tailscale and SSH, ACL/firewall, CUPS; verify remote printing and security.
6. Configure maintenance, backup and bootable recovery media.

This phase is independently useful even if LILYGO firmware is not ready. Do not postpone reliable printing in favor of a custom management feature. If firmware incomplete, retain hotspot instructions and leave LILYGO disconnected or running status-only firmware. Validate the deployment network and emergency hotspots on site.

### Phase B — Local management display

Flash vendor example; validate LCD, backlight, both buttons and USB. Implement heartbeat, status messages, reconnect, screen timeout, and fake host fixture. Implement host observer daemon; keep Wi-Fi control read-only initially. Test disconnect and USB re-enumeration. Optional graceful reboot only after confirmation path works.

### Phase C — Independent Wi-Fi provisioning

Implement password-protected ESP32 AP/portal; session controls and local UI. Implement NM candidate transactions and rollback; test while the host is still connected, with changed SSID/password and no internet. Add automated state-machine tests with injected clocks. Test power loss at each transaction phase. Release only when host keeps reconnecting without requiring portal intervention. Bluetooth PAN optional; BLE and host-based balena portal deferred unless needed.

### Phase D — Installation

Install in a ventilated location and connect power, printer and controller. Confirm local Wi-Fi signal, network band, IP and Tailscale connectivity. Check printer voltage and mains cable compatibility separately. Print a test letter from an external network. Verify credentials change recovery using a temporary hotspot rather than disrupting the household router without agreement. Test power cycle; provide recovery card, leave original wireless card and tested recovery media, photograph cable connections and record tested versions (no secret labels in photos).

## 14. Acceptance test matrix

All tests are pending unless explicitly recorded in deployment inventory; no test results are implied by this document. Suggested targets apply to healthy hardware and a known working network.

| ID | Scenario | Pass criteria |
|---|---|---|
| H01 | Cold boot on factory Wi-Fi | Stable Linux boot, card association, Tailscale reachability |
| H02 | AX210 installed | Wi-Fi and Bluetooth recognized; sustained traffic; no firmware errors; repeat cold boots |
| H03 | AC removed/restored | Boots without human intervention; reconnect and CUPS ready |
| H04 | Overnight operation | No fan/noise from mini PC; no bright persistent display; temperatures acceptable |
| H05 | USB recovery boot | Installer/recovery boot with local keyboard and HDMI; restoration procedure works |
| N01 | 30-second router outage | Automatic recovery; no required manual action |
| N02 | 10-minute router outage | Automatic recovery after router returns; target within 2 min of availability |
| N03 | 24-hour outage | Keeps retrying; automatically returns when network returns |
| N04 | Internet outage, Wi-Fi remains associated | No forced provisioning or reboot; tailnet returns when ISP recovers |
| N05 | Same SSID/new password | New credential portal succeeds; old profile recoverable until success |
| N06 | New SSID | Portal submits and commits correct profile; Tailscale returns |
| N07 | Incorrect password | Candidate times out; old profile retained; UI permits retry |
| N08 | DHCP failure | Distinct status; no destructive changes; recovery after DHCP restored |
| N09 | Old Wi-Fi returns while ESP32 portal open | Host reconnects without closing portal first |
| N10 | Phone hotspot enabled | Host joins in client mode; SSH possible over tailnet; return to home Wi-Fi tested |
| N11 | Bluetooth PAN (optional) | Actual family phone pairs and tethers; concurrent client retries; route preference works |
| N12 | Weak signal / intermittent disconnect | No reset storm; no credential deletion |
| M01 | ESP32 unplug/replug | Host printing and Wi-Fi unaffected; controller re-handshakes |
| M02 | Host daemon killed | systemd restarts; ESP32 detects stale heartbeat; host NM stays active |
| M03 | Host reboot with portal open | Stale sessions close; no AP lock; client auto-connect restored |
| M04 | ESP32 reboot during provisioning | Host rollback or completed commit; no stuck transaction |
| M05 | Host power loss mid-candidate | Reconciliation restores known-good policy; no orphan AP |
| M06 | Portal idle/absolute timeout | AP turns off; no stored credential leak |
| M07 | iOS/Android portal | Join with password; manual URL works even if captive assistant fails |
| M08 | Button holds, bounce, boot | Correct single action on release; no accidental reboot, no bootloader trap |
| M09 | Malformed or oversized serial/web inputs | Reject safely; no command injection, secrets in logs or crash |
| P01 | Remote PDF and GUI printing | Correct A4 layout, single expected copy, no LAN dependency |
| P02 | USB disconnected / printer off | Queue error visible; reconnect/retry works as designed |
| P03 | Paper/toner exhausted | Family-friendly error if printer exposes it; remote operator can inspect |
| P04 | Host reboot with queued document | Verify queue behavior; inspect before retransmit; no silent discard beyond defined policy |
| P05 | Job retention | Completed spool data removed as configured; backups exclude documents |
| S01 | Unauthorized tailnet client | Cannot print or SSH; admin restrictions intact |
| S02 | Household LAN client | Cannot access CUPS/SSH via LAN addresses |
| S03 | Portal access outside session | AP unavailable or requests rejected; no generic command execution |
| S04 | Update + reboot | Wi-Fi, CUPS, Tailscale, daemon and display recover |
| S05 | Backup restore | Recover on alternate boot or spare device, re-enroll unique tailnet identity |

Automated tests: fake monotonic clock, fake NM D-Bus events, association/DHCP/ISP separation, timeout boundaries, duplicate requests, concurrent setup submissions, candidate commit/rollback, serial fragmentation and reconnection, invalid frames, stale boot IDs, button duration boundaries and no-password logging. Hardware-in-loop tests are necessary for real Wi-Fi/USB/driver behavior. Capture dates, versions and pass/fail evidence.

## 15. Operations runbook

| Symptom | First action | Next action |
|---|---|---|
| Screen says reconnecting | Wait for router; no manual reset required | Check remote health after network returns |
| Home network changed | Hold SETUP and enter new Wi-Fi via portal | If unavailable, enable previously configured phone hotspot and contact operator |
| Wi-Fi connected but remote access offline | Check ISP/router | Operator checks Tailscale health/identity when connectivity returns |
| Printer offline | Check printer power, paper, USB and error lights | Operator inspects `lpstat -t` and CUPS logs |
| LILYGO display blank | Press button to wake; check USB | Replug display; printing should continue independently |
| Computer not responding | Check power and HP power light | Physical power cycle with operator guidance; use local console if needed |
| AX210 fails | In-person replacement with original module | Re-test saved profiles and regulatory settings |
| OS boot failure | Local HDMI + keyboard, tested USB boot | Restore/reinstall from backup; re-enroll tailnet as needed |

Operator commands (avoid changing connectivity over sole remote session):

```sh
ssh printbox1
uptime
systemctl --failed
nmcli device status
nmcli connection show --active
ip route
iw dev
tailscale status
lpstat -t
journalctl -u NetworkManager -u tailscaled -u cups -u print-appliance --since '-30 min'
df -h /
sudo cupsd -t
# Use only after diagnosing a stopped queue:
sudo cupsenable letters
sudo cupsaccept letters
```

If remote access is unavailable, the operator cannot run these commands until a fallback link or local console is restored. Don't remotely reboot repeatedly when no local recovery assistance is available. A smart plug is optional and shares dependency on its own network; no promise of access when the router is offline.

### Family instruction card (print in large type, fill in local values)

**Your letter printer**

- If the printer is working, no action is needed. The little screen normally goes dark; press a button to check it.
- If it says RECONNECTING, wait. The computer tries to reconnect on its own.
- If the home Wi-Fi name or password has changed: hold SETUP for 3 seconds, then release. On your phone, join the setup Wi-Fi shown on screen using the displayed setup password. If no page opens, type `http://192.168.4.1/` in your browser. Select your home Wi-Fi and enter its password. Wait for the result, then return your phone to home Wi-Fi. Do not unplug during setup.
- If setup does not work, turn on your previously configured phone hotspot and contact your Printbox administrator. If using an iPhone, keep the Personal Hotspot settings screen open initially. Leave the hotspot on until instructed otherwise.
- If the printer needs paper, load A4. If an error persists, contact your Printbox administrator before deleting jobs or resetting the computer.
- If the screen says COMPUTER NOT RESPONDING, check the PC power. If instructed, unplug the PC power adapter, wait about 10 seconds, reconnect. Do not hold the BOOT button or factory-reset anything.

- Support contact: ____________________
- Emergency hotspot phone: ____________________
- Setup button label/location: ____________________

Use a reduced card with only hotspot recovery if provisioning firmware is not installed. Never print actual household Wi-Fi credentials on the card.

## 16. Risks, unknowns and decisions still to validate

| Risk / unknown | Mitigation or decision |
|---|---|
| AX210 BIOS/electrical compatibility not established specifically on t430 | Test before deployment and keep the AC 9260. Wi-Fi 5 is sufficient for letters. |
| Actual RAM, storage, wireless variant and BIOS recovery menu unknown | Inspect actual unit; confirm adapter and antennas. |
| eMMC aging and single-device failure | Limit writes, backup, test alternate USB boot; replace unit if necessary. |
| 6 GHz antenna suitability and local regulatory approval unverified | Use supported 2.4/5 GHz channels. |
| Custom controller firmware/daemon not implemented | Stage deployment; minimum viable hotspot fallback works independently of firmware. |
| Phone hotspot/PAN compatibility varies | Test actual phones and permissions; PAN optional. |
| Captive portal security and browser behavior | Physical activation, random WPA2 session credentials, timeouts, test manual URL; no household credential persistence on controller. |
| CUPS print model/backend and queue retry behavior unknown | Select actual supported backend, test job retention and failure cases. |
| Tailscale remote reachability in deployment network not measured | Test from an external network and verify tailnet policy and recovery options. |
| Local ESP32 cannot recover host power or kernel freeze | Physical power cycle; optional independent power switch later. |
| Router downtime is not the same as ISP or tailnet downtime | Independent health signals; no automatic provisioning for WAN-only failure. |
| Conventional full-disk encryption omitted | Accept physical-access risk; encrypt off-device backups and minimize private job retention. |
| Firmware, daemon and host policy example snippets not tested | Review against installed versions; use acceptance matrix before reliance. |

No purchases, live price checks, actual printer integration, firmware implementation, or real-world hardware testing are represented as completed. The design assumes the HP t430 and AX210 are the selected hardware, but the original card is a supported fallback; actual purchase status was not provided. Prices and timing thresholds are engineering estimates. New design choices include physically activated rather than indefinitely automatic ESP32 provisioning, bounded credential transactions, and conventional SSH as the initial administrative path. These can be adjusted after testing.

## 17. Reference links

Primary technical documentation and useful hardware research (consult actual installed release documentation during implementation):

- HP t430: [HP datasheet](https://h20195.www2.hp.com/v2/GetDocument.aspx?docname=4AA7-2899ENUC), [independent teardown](https://www.parkytowers.me.uk/thin/hp/t430/).
- Intel wireless: [AX210 specifications](https://www.intel.com/content/www/us/en/products/sku/204836/intel-wifi-6e-ax210-gig/specifications.html), [Linux iwlwifi driver](https://wireless.docs.kernel.org/en/latest/en/users/drivers/iwlwifi.html).
- Debian: [Trixie release information](https://www.debian.org/releases/trixie/), [installer](https://www.debian.org/distrib/netinst), [LTS coverage](https://wiki.debian.org/LTS).
- NetworkManager: [profile settings](https://networkmanager.pages.freedesktop.org/NetworkManager/NetworkManager/nm-settings-nmcli.html), [D-Bus interface](https://networkmanager.dev/docs/api/latest/gdbus-org.freedesktop.NetworkManager.html).
- balena: [WiFi Connect source and CLI](https://github.com/balena-os/wifi-connect).
- Tailscale: [Linux installation](https://tailscale.com/kb/1031/install-linux), [grants](https://tailscale.com/kb/1324/grants), [key expiry](https://tailscale.com/kb/1028/key-expiry), [tags](https://tailscale.com/kb/1068/tags).
- OpenPrinting: [CUPS configuration](https://openprinting.github.io/cups/doc/man-cupsd.conf.html), [sharing](https://openprinting.github.io/cups/doc/sharing.html), [lpadmin](https://openprinting.github.io/cups/doc/man-lpadmin.html), [ipp-usb](https://github.com/OpenPrinting/ipp-usb).
- LILYGO: [T-Display S3 product](https://lilygo.cc/products/t-display-s3), [board source and pinout](https://github.com/Xinyuan-LilyGO/T-Display-S3), [ESP-IDF display examples](https://github.com/Xinyuan-LilyGO/LilyGo-Display-IDF).
- Espressif: [ESP-IDF provisioning](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/provisioning/provisioning.html), [HTTP server](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/protocols/esp_http_server.html).
- systemd: [service units](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [journald configuration](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html).

---

**Recommended release criterion:** reliable, secure remote printing with automatic reconnect and tested emergency hotspot first. Add the LILYGO management plane only once it demonstrably cannot interfere with ordinary reconnects. Leave the final appliance simple enough that family need only load paper, power-cycle if instructed, or change Wi-Fi through a local phone browser.
