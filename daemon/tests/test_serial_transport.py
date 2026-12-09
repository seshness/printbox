import asyncio
import importlib.util
import json
import os
import pty
import tempfile
import time
import unittest
from pathlib import Path

from appliance.main import run_serial
from appliance.provisioning import Controller
from appliance.serial_protocol import encode
from appliance.state import Health


class NoNetwork:
    pass


@unittest.skipUnless(importlib.util.find_spec("serial"), "pyserial is required for the PTY test")
class SerialTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_rehandshake_with_new_device_at_same_path(self):
        controller = Controller(NoNetwork(), Health(time.monotonic()))
        with tempfile.TemporaryDirectory() as directory:
            port = Path(directory) / "controller"
            first, first_slave = self.connect(port)
            task = asyncio.create_task(run_serial(str(port), controller))
            second = second_slave = None
            try:
                _, first_hello = await self.wait_for(first, "hello")
                os.write(first, encode("hello", role="controller", firmware="1.0.0", boot_id="esp-a"))
                await self.wait_for(first, "status")
                os.write(first, encode(
                    "setup_open", id="request-1", session="session-1", source="physical_button",
                ))
                await self.wait_for(first, "status", phase="open")
                os.close(first)
                first = None
                os.close(first_slave)
                first_slave = None

                port.unlink()
                second, second_slave = self.connect(port)
                _, next_hello = await self.wait_for(second, "hello")
                self.assertNotEqual(next_hello["boot_id"], first_hello["boot_id"])
                os.write(second, encode("hello", role="controller", firmware="1.0.0", boot_id="esp-b"))
                await self.wait_for(second, "status", phase="closed")
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                for descriptor in (first, first_slave, second, second_slave):
                    if descriptor is not None:
                        os.close(descriptor)

    @staticmethod
    def connect(path):
        master, slave = pty.openpty()
        os.set_blocking(master, False)
        path.symlink_to(os.ttyname(slave))
        return master, slave

    @staticmethod
    async def wait_for(fd, message_type, phase=None):
        partial = b""
        async with asyncio.timeout(6):
            while True:
                try:
                    partial += os.read(fd, 4096)
                except BlockingIOError:
                    pass
                while b"\n" in partial:
                    line, partial = partial.split(b"\n", 1)
                    item = json.loads(line)
                    if item["type"] == message_type and (
                        phase is None or item.get("provisioning") == phase
                    ):
                        return line, item
                await asyncio.sleep(0.02)
