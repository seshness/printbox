# Printbox provisioning

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Run from the repository root with uv and OpenSSH. Copy the example for a new inventory.

```sh
uv sync --locked
cp -n ansible/inventory.example.yml ansible/inventory.yml
uv run --locked ansible-inventory -i ansible/inventory.yml --graph
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml --syntax-check
```

Set each host's address, named SSH administrator and Wi-Fi interface in the
private copy of the [example inventory](inventory.example.yml).

With key-based SSH and sudo ready on Debian 13, bootstrap `printbox1`.

```sh
uv run --locked ansible-playbook -i ansible/inventory.yml ansible/playbook.yml \
  --limit printbox1 -e printbox_bootstrap_only=true
```

[Deploy one appliance](../docs/deployment.md) ·
[Install saved Wi-Fi profiles](../docs/wifi.md) ·
[Provisioning reference](../docs/provisioning.md)
