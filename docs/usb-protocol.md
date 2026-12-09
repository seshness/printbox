# USB controller protocol v1

![Diátaxis category: Reference](https://img.shields.io/badge/Di%C3%A1taxis-Reference-6f42c1)
<!-- Diátaxis: https://diataxis.fr/ -->

## Transport and framing

The controller and daemon exchange UTF-8 JSON objects over USB CDC at nominal
115200 baud. Each frame ends with LF and occupies at most 4096 bytes before
LF. Discard an oversized, malformed, or expired frame and resume at the next
LF. Use unique, opaque ASCII IDs for boots, sessions, and requests.

The host announces its boot ID on serial connect. The controller sends its
hello on boot and while waiting for the host. After controller hello, the host
sends full status at least every two seconds during normal operation. A new
boot ID or lost serial link invalidates the prior session. The controller stops
accepting credentials after fifteen seconds without valid status. Only status
messages count as a heartbeat.

## Setup requests

A physical hold opens a single setup session. Scans and credential requests
require its nonce and a fresh request ID. The host caches each result for that
session and may replay it on duplicate requests. A retry with new credentials
uses a new ID. An accepted credential result means the profile passed local
association and IP validation and was committed. Internet and peer reachability
can remain unknown.

The schema specifies direction-dependent fields. Enforce byte limits, framing,
session authorization and state transitions separately from schema validation.
Support printable UTF-8 SSIDs of 1–32 bytes, and WPA personal credentials of
8–63 printable ASCII characters or a 64-digit hexadecimal key for WPA2.
Preserve credential whitespace exactly. Keep input frames out of logs.

[JSON Schema](../protocol/schema.json) · [Example exchange](../protocol/fixtures/success.jsonl) ·
[Bench tutorial](controller-bench.md)
