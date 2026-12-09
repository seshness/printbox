# Printbox

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

## Workstation setup

Install uv, then run from the repository root. [uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/)

```sh
uv sync --locked
uv run --locked ansible-vault --version
uv run --locked ansible-playbook -i ansible/inventory.example.yml ansible/playbook.yml --syntax-check
```

## Local checks

```sh
uv run --locked python -m unittest discover -s ansible/tests -v
uv run --locked --group dev python -m unittest discover -s daemon/tests -v
uv run --locked --group firmware pio run --project-dir firmware/lilygo
sh firmware/lilygo/tests/run-native.sh
```

See the [workstation guide](docs/workstation.md) for compiler and CUPS dependencies.

[Documentation index](docs/index.md) · [Deploy](docs/deployment.md) · [Connect to a printer](docs/connect-printer.md) ·
[Operate](docs/operations.md) · [Family recovery card](docs/family-recovery.md) ·
[Technical design](docs/design.md)

[Ansible](ansible/) · [Daemon](daemon/) · [Firmware](firmware/lilygo/) ·
[USB protocol](protocol/) · [systemd](systemd/) · [Recovery](recovery/)
