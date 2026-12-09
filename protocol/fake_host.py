"""Exercise a connected controller without touching NetworkManager or a printer."""

import argparse
import asyncio
import time

from appliance.main import run_serial
from appliance.provisioning import Controller
from appliance.state import Health


class DemoNetwork:
    def __init__(self, reject):
        self.reject = reject

    async def scan(self):
        return [
            {"ssid": "Example Home", "security": "wpa2-personal", "signal": 84},
            {"ssid": 'Quotes "<>&"', "security": "wpa3-personal", "signal": 61},
        ]

    async def provision(self, ssid, password, security, hidden):
        await asyncio.sleep(3)
        if self.reject:
            return {"result": "rejected", "reason": "activation_failed"}
        return {"result": "accepted", "internet": "unknown"}


async def run(port, reject):
    health = Health(time.monotonic())
    health.update_wifi({"state": "ip_ready", "ssid": "Example Home", "signal": 87}, time.monotonic())
    health.tailscale = {"state": "running", "peer": "unknown"}
    health.printer = {"state": "idle", "queue_depth": 0}
    controller = Controller(DemoNetwork(reject), health)
    controller.network_ready = True
    try:
        await run_serial(port, controller)
    finally:
        await controller.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial-device", required=True, help="Port for the attached test controller")
    parser.add_argument("--reject", action="store_true", help="Simulate a Wi-Fi activation failure")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.serial_device, args.reject))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
