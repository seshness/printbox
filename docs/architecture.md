# How Printbox stays reachable

![Diátaxis category: Explanation](https://img.shields.io/badge/Di%C3%A1taxis-Explanation-9a6700)
<!-- Diátaxis: https://diataxis.fr/ -->

Printbox runs CUPS on two Debian 13 thin clients, `printbox1` and `printbox2`.
Each operates independently and accepts IPP printing over Tailscale. The printer
connects to its host over USB. Ansible provisions each host separately, with
its own SSH keys and Tailscale identity.

Administrators can use key or password authentication over Tailscale or an
Ethernet interface configured for wired recovery. Root login is disabled.

NetworkManager keeps the host radio in Wi-Fi client mode and retries saved
networks during an outage. The LILYGO controller has its own radio, so it can
open a temporary setup network for a phone while the host keeps retrying.
A saved emergency phone hotspot gives the host another route when the home
network is unavailable.

The controller displays host status and sends setup requests over USB. The
host scans for networks and validates new credentials before committing them.
The controller depends on host power and a responsive daemon to complete that
work. Printing and Wi-Fi can continue with the controller disconnected.

The original design records the hardware choices, tradeoffs and full acceptance
matrix. Follow the current inventory's two hostnames when provisioning.
[Technical design](design.md) · [Deployment guide](deployment.md)
