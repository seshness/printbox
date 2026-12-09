# Backup and rebuild

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

## Back up

From the operator machine, use age and a verified SSH alias. Replace the public
recipient and adjust the paths to match the appliance.

```sh
set -o pipefail
ssh -T printbox1 sudo -n tar -C / -czf - \
  etc/NetworkManager/system-connections \
  etc/cups/cupsd.conf etc/cups/printers.conf \
  etc/print-appliance/config.toml \
  | age -r 'AGE_PUBLIC_RECIPIENT' -o 'printbox1-config.tar.gz.age'
```

Follow the [backup guide](../docs/backup-and-rebuild.md#back-up) to verify the archive.

## Restore

Use the [restore procedure](../docs/backup-and-rebuild.md#restore) and
[deployment guide](../docs/deployment.md).
