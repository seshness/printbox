"""Build a periodic status snapshot from independent health signals."""

from .serial_protocol import valid_ssid

WIFI_STATES = ("unknown", "disconnected", "activating", "associated", "ip_ready")
OFFLINE_GRACE = 300


class Health:
    def __init__(self, now):
        self.wifi = {"state": "unknown"}
        self.tailscale = {"state": "unknown", "peer": "unknown"}
        self.internet = "unknown"
        self.printer = {"state": "unknown"}
        self.offline_since = now
        self.seq = 0

    def update_wifi(self, sample, now):
        state = sample.get("state")
        self.wifi = {"state": state if state in WIFI_STATES else "unknown"}
        if valid_ssid(sample.get("ssid")):
            self.wifi["ssid"] = sample["ssid"]
        if type(sample.get("rssi_dbm")) is int and -127 <= sample["rssi_dbm"] <= 0:
            self.wifi["rssi_dbm"] = sample["rssi_dbm"]
        if type(sample.get("signal")) is int and 0 <= sample["signal"] <= 100:
            self.wifi["signal"] = sample["signal"]
        if state in ("associated", "ip_ready", "unknown"):
            self.offline_since = None
        elif self.offline_since is None:
            self.offline_since = now

    def snapshot(self, now, provisioning):
        self.seq = (self.seq + 1) % (2**32)
        return {
            "seq": self.seq,
            "wifi": self.wifi,
            "internet": self.internet,
            "tailscale": self.tailscale,
            "printer": self.printer,
            "provisioning": provisioning,
            "setup_hint": (
                self.offline_since is not None and now - self.offline_since >= OFFLINE_GRACE
            ),
        }
