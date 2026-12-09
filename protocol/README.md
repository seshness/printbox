# USB controller protocol v1

![Diátaxis category: How-to guide](https://img.shields.io/badge/Di%C3%A1taxis-How--to%20guide-green)
<!-- Diátaxis: https://diataxis.fr/ -->

## Try a real controller on the bench

Connect a flashed board. Run from the repository root with its actual USB port.

```sh
uv run --locked --group dev python protocol/fake_host.py --serial-device /dev/cu.usbmodemEXAMPLE
```

Use placeholder credentials. Add `--reject` to simulate a failed join.
Follow the [bench tutorial](../docs/controller-bench.md) to try both outcomes.

[Protocol reference](../docs/usb-protocol.md) · [JSON Schema](schema.json) ·
[Example exchange](fixtures/success.jsonl)
