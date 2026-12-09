# Back up and rebuild an appliance

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Keep verified Debian 13 amd64 installation media, a known-good ESP32 firmware
binary, a USB data cable and offline access to the repository. Test UEFI USB
boot with a keyboard and HDMI display while the appliance is healthy. Save
the revision, host-specific hardware inventory, printer driver choice and
network interface names with the recovery media.

## Back up

Back up the private deployment inputs from the provisioning workstation as well
as the appliance. Commit the source tree and record the revision. From the
repository root, archive the inventory and vault file to your `age` recipient.
Include `ansible/host_vars` if used. Keep the `age` identity and the Ansible Vault
password in your recovery records, separate from the archive.

```sh
set -o pipefail
tar -czf - ansible/inventory.yml ansible/vault/wifi.yml \
  | age -r 'AGE_PUBLIC_RECIPIENT' -o printbox-deployment.tar.gz.age
age -d -i /path/to/age-identity printbox-deployment.tar.gz.age | tar -tzf -
```

Store the archive off the provisioning workstation. Test the actual restore
into an isolated directory and verify that `ansible-inventory --graph` reads the
restored inventory and `ansible-vault view` opens the restored vault. Discard
console output from the vault check with `>/dev/null`.

Take a selective encrypted backup while the box is reachable. Store the
off-box encryption identity and recovery materials separately. Include the
verified NetworkManager profiles, CUPS queue configuration and printer driver
settings, and the daemon configuration. Install age on the operator machine
and replace the public recipient before running this command there.

```sh
set -o pipefail
ssh -T printbox1 sudo -n tar -C / -czf - \
  etc/NetworkManager/system-connections \
  etc/cups/cupsd.conf etc/cups/printers.conf \
  etc/print-appliance/config.toml \
  | age -r 'AGE_PUBLIC_RECIPIENT' -o 'printbox1-config.tar.gz.age'
```

Adjust that list to match the files present on the appliance. Include
`etc/cups/ppd` if the chosen driver uses it. Use an SSH administrator with
an authorized noninteractive sudo session, or take the backup from the local
console using equivalent tools. Verify the resulting archive by decrypting it
to a tar listing. The recipient above is a placeholder. Keep printing spools,
logs, identity keys, and the daemon's transient transaction journal outside
the archive.

## Restore

1. Boot the USB installer or tested recovery system. If replacing the disk or
   thin client, use the [deployment guide](deployment.md) and enroll a
   fresh Tailscale node. Revoke any retired tailnet identity after verifying the
   replacement. Verify any new SSH host key against the local console.
2. With the archive owner present, inspect the archive manifest and extract
   only the expected files into a root-only temporary directory. Restore
   individual settings after checking interface and printer identifiers.
   Keep NetworkManager connection files root-owned and mode 0600, then reload
   them with `sudo nmcli connection reload` from the console.
3. Provision the target in Ansible and verify ordinary Wi-Fi, emergency Wi-Fi,
   the tailnet firewall, printing and the local display. If the EXTERNAL USB
   boot path is the only working drive, record it before leaving the appliance.
