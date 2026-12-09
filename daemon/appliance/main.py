"""Run the print appliance management service independently of connectivity."""

import argparse
import asyncio
import logging
import os
import re
import signal
import socket
import sys
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import printing, tailnet
from .provisioning import Controller
from .serial_protocol import FrameReader
from .state import Health

LOGGER = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 2


@dataclass(frozen=True)
class Config:
    wifi_interface: str
    printer_queue: str = "letters"
    serial_device: str = "/dev/print-appliance"
    journal_path: str = "/var/lib/print-appliance/wifi-transaction.json"

    @classmethod
    def load(cls, path):
        with path.open("rb") as source:
            config = cls(**tomllib.load(source))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", config.wifi_interface):
            raise ValueError("invalid wifi_interface")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,127}", config.printer_queue):
            raise ValueError("invalid printer_queue")
        device = Path(config.serial_device)
        if device != Path("/dev/print-appliance") and (
            device.parent not in (Path("/dev/serial/by-id"), Path("/dev/serial/by-path"))
            or device.name in ("", ".", "..")
        ):
            raise ValueError("serial_device must be a stable controller path")
        if not Path(config.journal_path).is_absolute():
            raise ValueError("journal_path must be absolute")
        return config


async def run_serial(device, controller):
    import serial

    while True:
        try:
            with serial.Serial(
                device, 115200, timeout=0, write_timeout=0, exclusive=True,
            ) as link:
                controller.reset()
                link.reset_input_buffer()
                await write_frame(link, controller.hello())
                await serve_link(link, controller)
        except OSError:
            if controller.controller_boot is not None:
                LOGGER.info("Controller serial link lost")
        finally:
            controller.reset()
        await asyncio.sleep(1)


async def serve_link(link, controller):
    reader = FrameReader()
    next_status = 0
    while True:
        now = time.monotonic()
        controller.expire()
        data = link.read(8192)
        for msg in reader.feed(data, now):
            previous_boot = controller.controller_boot
            controller.receive(msg)
            if controller.controller_boot != previous_boot:
                LOGGER.info("Controller handshake established")
        if controller.tx:
            await write_frame(link, controller.tx.popleft())
        if controller.controller_boot is not None and now >= next_status:
            await write_frame(link, controller.status())
            next_status = now + HEARTBEAT_SECONDS
        await asyncio.sleep(0.05)


async def write_frame(link, frame):
    # pyserial opens the POSIX port in nonblocking mode. Write in bounded
    # chunks without waiting for the device while other services need the loop.
    pending = memoryview(frame)
    async with asyncio.timeout(0.5):
        while pending:
            try:
                written = os.write(link.fileno(), pending)
            except BlockingIOError:
                written = 0
            pending = pending[written:]
            if pending:
                await asyncio.sleep(0.01)


async def run_wifi(network, health, controller):
    while True:
        try:
            await network.start()
            controller.network_ready = True
            while True:
                status = await network.status()
                health.update_wifi(status, time.monotonic())
                health.internet = network.internet
                await asyncio.sleep(1)
        except Exception as error:
            LOGGER.warning("NetworkManager status unavailable (%s); retrying", type(error).__name__)
        finally:
            controller.network_ready = False
            await controller.close()
            await network.close()
            health.update_wifi({"state": "unknown"}, time.monotonic())
            health.internet = "unknown"
        await asyncio.sleep(5)


async def sample(refresh, consume, name):
    while True:
        try:
            consume(await refresh())
        except Exception as error:
            LOGGER.warning("%s status unavailable (%s)", name, type(error).__name__)
            consume({"state": "unknown"})
        await asyncio.sleep(20)


async def notify_watchdog(address, interval):
    if address.startswith("@"):
        address = "\0" + address[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as link:
        link.setblocking(False)
        loop = asyncio.get_running_loop()
        while True:
            await loop.sock_sendto(link, b"WATCHDOG=1", address)
            await asyncio.sleep(interval)


async def run(config):
    from .networking import NetworkManager

    network = NetworkManager(config.wifi_interface, Path(config.journal_path))
    health = Health(time.monotonic())
    controller = Controller(network, health)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for event in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(event, stop.set)

    watchdog_usec = int(os.environ.get("WATCHDOG_USEC", "0"))
    watchdog_pid = int(os.environ.get("WATCHDOG_PID", str(os.getpid())))
    notify_address = os.environ.get("NOTIFY_SOCKET")
    tasks = [
        asyncio.create_task(run_wifi(network, health, controller)),
        asyncio.create_task(run_serial(config.serial_device, controller)),
        asyncio.create_task(sample(
            lambda: printing.monitor(config.printer_queue),
            lambda value: setattr(health, "printer", value), "CUPS",
        )),
        asyncio.create_task(sample(
            tailnet.monitor, lambda value: setattr(health, "tailscale", value), "Tailscale",
        )),
    ]
    if notify_address and watchdog_usec > 0 and watchdog_pid == os.getpid():
        tasks.append(asyncio.create_task(notify_watchdog(notify_address, watchdog_usec / 2_000_000)))
    stop_task = asyncio.create_task(stop.wait())
    try:
        done, _ = await asyncio.wait([*tasks, stop_task], return_when=asyncio.FIRST_COMPLETED)
        for task in done - {stop_task}:
            task.result()
    finally:
        for task in [*tasks, stop_task]:
            task.cancel()
        await asyncio.gather(*tasks, stop_task, return_exceptions=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("/etc/print-appliance/config.toml"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        config = Config.load(args.config)
    except (OSError, TypeError, ValueError) as error:
        LOGGER.error("Cannot load appliance configuration (%s)", type(error).__name__)
        return 2
    try:
        asyncio.run(run(config))
    except Exception as error:
        LOGGER.error("Management service failed (%s)", type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
