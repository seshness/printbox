# Set up a Printbox workstation

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

Install uv and OpenSSH, then run from the repository root. uv selects Python
3.13 and uses `uv.lock` for the workstation tools and daemon dependencies.
The default group installs Ansible Core, including Vault. [uv installation instructions](https://docs.astral.sh/uv/getting-started/installation/)

```sh
uv sync --locked
uv run --locked ansible-vault --version
uv run --locked ansible-inventory -i ansible/inventory.example.yml --graph
uv run --locked ansible-playbook -i ansible/inventory.example.yml ansible/playbook.yml --syntax-check
```

## Run local checks

The `dev` group installs the daemon and its Python dependencies. To build
PyCUPS, install Xcode Command Line Tools on macOS or `build-essential` and
`libcups2-dev` on Debian. If you use Debian's system Python, install
`python3-dev` as well. To install all workstation groups at once, run
`uv sync --locked --all-groups`. On the appliances, the systemd service uses
Debian's Python packages installed by Ansible.

```sh
uv run --locked python -m unittest discover -s ansible/tests -v
uv run --locked --group dev python -m unittest discover -s daemon/tests -v
uv run --locked --group firmware pio run --project-dir firmware/lilygo
sh firmware/lilygo/tests/run-native.sh
```

The Ansible tests render saved Wi-Fi profiles from sample data. The daemon
tests use fake NetworkManager and controller inputs. The firmware build uses
the pins in [platformio.ini](../firmware/lilygo/platformio.ini).
Use the [release checklist](deployment.md#first-release-checklist) to verify
the actual printer, Wi-Fi radios, phone browsers, power recovery and remote
printing.
