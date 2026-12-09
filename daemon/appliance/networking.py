"""Observe and provision the appliance's Wi-Fi device through NetworkManager."""

import asyncio
import ipaddress
import logging
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import uuid4

from .network_dbus import (
    ACTIVE, AP, DEVICE, NM, NONE, PROFILE, ROOT, SETTINGS, SETTINGS_PATH,
    VANISHED, WIRELESS, NetworkBus, NetworkError, candidate_settings,
)
from .network_journal import Journal, Transaction
from .serial_protocol import SECURITY, valid_password, valid_ssid


LOG = logging.getLogger(__name__)
ACTIVATION_TIMEOUT = 75
CHECKPOINT_TIMEOUT = 120
RECOVERY_TIMEOUT = 25
SCAN_WAIT = 12
SCAN_TIMEOUT = 20
OBSERVATION_INTERVAL = 10
MAX_SCAN_NETWORKS = 24

# NetworkManager device states and active-connection states.
PREPARE = 40
IP_CONFIG = 70
ACTIVATED = 100
ACTIVE_ACTIVATED = 2
ACTIVE_DEACTIVATING = 3


class Rejected(Exception):
    pass


@dataclass(frozen=True)
class Snapshot:
    state: str
    ssid: bytes = b""
    signal: int | None = None
    active_path: str = NONE
    active_uuid: str | None = None
    active_state: int = 0
    routed: bool = False

    def wifi(self) -> dict:
        status = {"state": self.state}
        if name := _ssid_text(self.ssid):
            status["ssid"] = name
        if self.signal is not None:
            status["signal"] = self.signal
        return status


class NetworkManager:
    def __init__(self, interface: str, journal_path: Path):
        self.interface = interface
        self._bus = NetworkBus()
        self._journal = Journal(journal_path)
        self._wifi = {"state": "unknown"}
        self.internet = "unknown"
        self._scan_rows = []
        self._radio = asyncio.Lock()
        self._lifecycle = asyncio.Lock()
        self._observer = None
        self._cancel = asyncio.Event()
        self._closing = False
        self._recovery_warning = False
        self._recover_after = 0.0

    async def start(self) -> None:
        async with self._lifecycle:
            if self._observer is not None:
                return
            self._closing = False
            try:
                await self._refresh()
                await self._retry_recovery()
            except asyncio.CancelledError:
                self._bus.close()
                raise
            self._observer = asyncio.create_task(self._observe(), name="wifi-observer")

    async def close(self) -> None:
        async with self._lifecycle:
            self._closing = True
            self._cancel.set()
            self._bus.wake()
            if self._observer is not None:
                self._observer.cancel()
                await asyncio.gather(self._observer, return_exceptions=True)
                self._observer = None
            async with self._radio:
                self._bus.close()
                self._wifi = {"state": "unknown"}
                self.internet = "unknown"
                self._scan_rows = []

    async def status(self) -> dict:
        """Return the last observed Wi-Fi snapshot without a D-Bus round trip."""
        observer = self._observer
        if observer is not None and observer.done():
            self._wifi = {"state": "unknown"}
            if not observer.cancelled() and observer.exception() is not None:
                raise NetworkError("wifi_observer_failed")
            raise NetworkError("wifi_observer_stopped")
        return self._wifi.copy()

    async def _refresh(self) -> None:
        try:
            # Don't reconnect a system-bus client in the middle of a mutation.
            if not self._radio.locked():
                await self._bus.start()
            owner = await self._bus.owner()
            device = await self._bus.device(owner, self.interface)
            snapshot = await self._snapshot(owner, device)
            if snapshot.state != "ip_ready":
                devices, = await self._bus.call(owner, ROOT, NM, "GetDevices")
                for other in sorted(devices):
                    if other == device:
                        continue
                    candidate = await self._snapshot(owner, other)
                    if candidate.state == "ip_ready":
                        snapshot = candidate
                        break
            self._wifi = snapshot.wifi()
        except NetworkError:
            self._wifi = {"state": "unknown"}
            self._scan_rows = []
            self.internet = "unknown"
            return
        try:
            manager = await self._bus.properties(owner, ROOT, NM)
        except NetworkError:
            manager = {}
        self.internet = "unknown"
        if manager.get("ConnectivityCheckEnabled") and manager.get("ConnectivityCheckAvailable"):
            self.internet = {1: "degraded", 2: "degraded", 3: "degraded", 4: "reachable"}.get(
                manager.get("Connectivity"), "unknown",
            )

    async def _observe(self) -> None:
        loop = asyncio.get_running_loop()
        retry_at = loop.time()
        while True:
            event = self._bus.changed
            if loop.time() >= retry_at:
                await self._retry_recovery()
                retry_at = loop.time() + OBSERVATION_INTERVAL
            await self._refresh()
            if await _wait_for_change(event, max(0, retry_at - loop.time())):
                await asyncio.sleep(0.1)  # Coalesce AP and device property bursts.

    async def _retry_recovery(self) -> None:
        if self._radio.locked():
            return
        async with self._radio:
            if await self._reconcile():
                self._recovery_warning = False
            elif not self._recovery_warning:
                LOG.warning("Wi-Fi transaction recovery is pending")
                self._recovery_warning = True

    async def _snapshot(self, owner: str, device: str) -> Snapshot:
        if device == NONE:
            return Snapshot("disconnected")
        props = await self._bus.properties(owner, device, DEVICE)
        if not props:
            return Snapshot("disconnected")
        if props.get("DeviceType") != 2:
            return Snapshot("unknown")
        state = props.get("State", 0)
        if state == 0:
            return Snapshot("unknown")
        if state < PREPARE or state > ACTIVATED:
            return Snapshot("disconnected")
        wifi = await self._bus.properties(owner, device, WIRELESS)
        ap = await self._bus.properties(owner, wifi.get("ActiveAccessPoint", NONE), AP)
        ssid = bytes(ap.get("Ssid", b""))
        signal = ap.get("Strength", -1)
        active_path = props.get("ActiveConnection", NONE)
        active = await self._bus.properties(owner, active_path, ACTIVE)
        active_state = active.get("State", 0)
        associated = IP_CONFIG <= state and bool(ssid)
        ready = routed = False
        if associated:
            for family in ("4", "6"):
                config = await self._bus.properties(
                    owner, props.get(f"Ip{family}Config", NONE), f"{NM}.IP{family}Config",
                )
                if _usable_address(config):
                    ready = True
                    routed |= bool(config.get("Gateway")) or any(
                        route["prefix"].value == 0 for route in config.get("RouteData", [])
                    )
        return Snapshot(
            "ip_ready" if ready else "associated" if associated else "activating",
            ssid, signal if 0 <= signal <= 100 else None,
            active_path, active.get("Uuid"), active_state, routed,
        )

    async def _managed_device(self, owner: str) -> str:
        path = await self._bus.device(owner, self.interface)
        device = await self._bus.properties(owner, path, DEVICE)
        if device.get("DeviceType") != 2 or not device.get("Managed"):
            raise Rejected("wifi_unavailable")
        return path

    async def scan(self) -> list[dict]:
        if self._observer is None or self._observer.done() or self._closing:
            return []
        if self._radio.locked():
            return [row.copy() for row in self._scan_rows]
        async with self._radio:
            try:
                async with asyncio.timeout(SCAN_TIMEOUT):
                    owner = await self._bus.owner()
                    device = await self._managed_device(owner)
                    await self._request_scan(owner, device)
                    paths, = await self._bus.call(owner, device, WIRELESS, "GetAllAccessPoints")
                    rows = {}
                    for offset in range(0, len(paths), 16):
                        batch = await asyncio.gather(*(
                            self._bus.properties(owner, path, AP)
                            for path in paths[offset:offset + 16]
                        ))
                        for ap in batch:
                            label = _ssid_text(bytes(ap.get("Ssid", b"")))
                            if not label or ap.get("Mode") != 2:
                                continue
                            key = (label, _security(ap))
                            signal = min(ap.get("Strength", 0), 100)
                            rows[key] = max(rows.get(key, 0), signal)
                    ranked = sorted(rows.items(), key=lambda row: (-row[1], row[0]))
                    self._scan_rows = [
                        {"ssid": ssid, "security": security, "signal": signal}
                        for (ssid, security), signal in ranked[:MAX_SCAN_NETWORKS]
                    ]
            except (NetworkError, Rejected, TimeoutError):
                self._scan_rows = []
            return [row.copy() for row in self._scan_rows]

    async def _request_scan(self, owner: str, device: str) -> None:
        before = await self._bus.properties(owner, device, WIRELESS)
        try:
            async with asyncio.timeout(SCAN_WAIT):
                event = self._bus.changed
                await self._bus.call(owner, device, WIRELESS, "RequestScan", "a{sv}", ({},))
                while True:
                    current = await self._bus.properties(owner, device, WIRELESS)
                    if not current or current.get("LastScan", -1) > before.get("LastScan", -1):
                        return
                    await event.wait()
                    event = self._bus.changed
        except NetworkError as exc:
            if not exc.denied and exc.name != DEVICE + ".NotAllowed":
                raise
        except TimeoutError:
            pass  # Use the latest APs NetworkManager has available.

    async def provision(self, ssid: str, password: str, security: str, hidden: bool) -> dict:
        validation = _validate(ssid, password, security, hidden)
        if validation:
            return _rejected(validation)
        if self._observer is None or self._observer.done() or self._closing:
            return _rejected("wifi_unavailable")
        if self._radio.locked():
            return _rejected("busy")
        async with self._radio:
            self._cancel.clear()
            operation = asyncio.create_task(
                self._provision(ssid.encode("utf-8"), password, security, hidden),
                name="wifi-provision",
            )
            try:
                return await asyncio.shield(operation)
            except asyncio.CancelledError:
                # Wait for any in-flight mutation, then roll it back before yielding.
                self._cancel.set()
                self._bus.wake()
                while not operation.done():
                    try:
                        await asyncio.shield(operation)
                    except asyncio.CancelledError:
                        continue
                operation.result()
                raise

    def _check_cancel(self) -> None:
        if self._cancel.is_set():
            raise Rejected("cancelled")

    async def _provision(self, ssid: bytes, password: str, security: str, hidden: bool) -> dict:
        if not await self._reconcile():
            return _rejected("recovery_pending")
        tx = None
        try:
            owner = await self._bus.owner()
            device = await self._managed_device(owner)
            before = await self._snapshot(owner, device)
            async with asyncio.timeout(5):
                priority = await self._bus.priority(owner, self.interface, ssid)
            self._check_cancel()

            candidate = str(uuid4())
            settings = candidate_settings(
                self._bus.variant, candidate, ssid, password,
                security, hidden, priority,
            )
            pending = Transaction(candidate, before.active_uuid)
            self._journal.write(pending)
            tx = pending
            # IN_MEMORY keeps the unverified credential out of persistent storage.
            path, _ = await self._bus.call(
                owner, SETTINGS_PATH, SETTINGS, "AddConnection2", "a{sa{sv}}ua{sv}",
                (settings, 0x02, {}),
            )
            self._check_cancel()

            bus_id = self._bus.bus_id
            checkpoint, = await self._bus.call(
                owner, ROOT, NM, "CheckpointCreate", "aouu", ([device], CHECKPOINT_TIMEOUT, 0),
            )
            tx = replace(tx, checkpoint=checkpoint, owner=owner, bus_id=bus_id)
            self._journal.write(tx)
            self._check_cancel()

            active, = await self._bus.call(
                owner, ROOT, NM, "ActivateConnection", "ooo", (path, device, NONE),
            )
            await self._await_candidate(owner, device, active, candidate, ssid)
            self._check_cancel()

            settings["connection"]["autoconnect"] = self._bus.variant("b", True)
            await self._bus.call(
                owner, path, PROFILE, "Update2", "a{sa{sv}}ua{sv}", (settings, 0x01, {}),
            )
            self._check_cancel()
            await self._bus.call(owner, ROOT, NM, "CheckpointDestroy", "o", (checkpoint,))
            self._check_cancel()

            self._journal.write(replace(tx, phase="committed"))
        except Rejected as exc:
            reason = str(exc)
        except NetworkError as exc:
            reason = "permission_denied" if exc.denied else "network_manager_error"
            if exc.name == "bus_timeout" and tx is not None:
                # A timed-out D-Bus write can still finish. Recheck its UUID after cleanup.
                self._recover_after = asyncio.get_running_loop().time() + OBSERVATION_INTERVAL
                return _rejected(reason if await self._reconcile(tx, clear=False) else "recovery_pending")
        except TimeoutError:
            reason = "network_manager_error"
        except OSError:
            reason = "journal_error"
        else:
            try:
                self._journal.clear()
            except OSError:
                LOG.warning("Could not clear the committed Wi-Fi transaction journal")
            return {"result": "accepted", "internet": "unknown"}

        if tx is not None and not await self._reconcile(tx):
            return _rejected("recovery_pending")
        return _rejected(reason)

    async def _await_candidate(
        self, owner: str, device: str, active: str, uuid: str, ssid: bytes,
    ) -> None:
        associated = False
        try:
            async with asyncio.timeout(ACTIVATION_TIMEOUT):
                while True:
                    self._check_cancel()
                    event = self._bus.changed
                    snapshot = await self._snapshot(owner, device)
                    if snapshot.active_path == active:
                        if snapshot.active_uuid == uuid and snapshot.ssid == ssid:
                            associated |= snapshot.state in ("associated", "ip_ready")
                            if snapshot.active_state == ACTIVE_ACTIVATED and snapshot.routed:
                                return
                        active_state = snapshot.active_state
                    else:
                        props = await self._bus.properties(owner, active, ACTIVE)
                        active_state = props.get("State", 0)
                    if not active_state or active_state >= ACTIVE_DEACTIVATING:
                        props = await self._bus.properties(owner, device, DEVICE)
                        reason = props.get("StateReason", (0, 0))[1]
                        raise Rejected("ip_failed" if reason in (5, 15, 16, 17) else "activation_failed")
                    await _wait_for_change(event, 2)
        except TimeoutError:
            raise Rejected("ip_timeout" if associated else "activation_timeout") from None

    async def _reconcile(self, tx: Transaction | None = None, *, clear: bool = True) -> bool:
        if tx is None and asyncio.get_running_loop().time() < self._recover_after:
            return False
        try:
            async with asyncio.timeout(RECOVERY_TIMEOUT):
                tx = tx or self._journal.read()
                if tx is None:
                    return True
                owner = await self._bus.owner()
                if tx.phase == "pending":
                    try:
                        rolled_back = await self._finish_checkpoint(owner, tx, "CheckpointRollback")
                    finally:
                        await self._discard_candidate(owner, tx.candidate)
                    if not rolled_back and tx.checkpoint is not None and tx.previous is not None:
                        await self._restore_previous(owner, tx.previous)
                else:
                    await self._finish_checkpoint(owner, tx, "CheckpointDestroy")
                if clear:
                    self._journal.clear()
        except (NetworkError, OSError, TimeoutError):
            return False
        return True

    async def _finish_checkpoint(self, owner: str, tx: Transaction, method: str) -> bool:
        if tx.checkpoint is None or owner != tx.owner or self._bus.bus_id != tx.bus_id:
            return False
        manager = await self._bus.properties(owner, ROOT, NM)
        if tx.checkpoint not in manager.get("Checkpoints", []):
            return False
        try:
            result = await self._bus.call(owner, ROOT, NM, method, "o", (tx.checkpoint,))
        except NetworkError as exc:
            if exc.name == NM + ".InvalidArguments":
                return False  # NetworkManager's timer removed it.
            raise
        if method == "CheckpointDestroy":
            return True
        outcomes, = result
        return bool(outcomes) and all(code == 0 for code in outcomes.values())

    async def _discard_candidate(self, owner: str, uuid: str) -> None:
        path = await self._bus.profile(owner, uuid)
        if path == NONE:
            return
        # Deleting the uniquely identified profile also deactivates its active connection.
        try:
            await self._bus.call(owner, path, PROFILE, "Delete")
        except NetworkError as exc:
            if exc.name not in VANISHED:
                raise

    async def _restore_previous(self, owner: str, uuid: str) -> None:
        device = await self._bus.device(owner, self.interface)
        props = await self._bus.properties(owner, device, DEVICE)
        if not props.get("Managed") or props.get("DeviceType") != 2:
            return
        active = await self._bus.properties(owner, props.get("ActiveConnection", NONE), ACTIVE)
        if active.get("State") in (1, ACTIVE_ACTIVATED):
            return  # Leave any association NetworkManager already resumed alone.
        try:
            path = await self._bus.profile(owner, uuid)
            if path != NONE:
                await self._bus.call(owner, ROOT, NM, "ActivateConnection", "ooo", (path, device, NONE))
        except NetworkError as exc:
            if exc.denied or exc.name in ("bus_timeout", "bus_unavailable"):
                raise
            # The previous network or profile may be unavailable. NM can retry saved profiles.


def _ssid_text(ssid: bytes) -> str:
    try:
        text = ssid.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    return text if valid_ssid(text) else ""


def _validate(ssid: str, password: str, security: str, hidden: bool) -> str | None:
    if not valid_ssid(ssid):
        return "invalid_ssid"
    if security not in SECURITY:
        return "unsupported_security"
    if not valid_password(password, security):
        return "invalid_password"
    if type(hidden) is not bool:
        return "invalid_hidden"
    return None


def _security(ap: dict) -> str:
    rsn = ap.get("RsnFlags", 0)
    wpa = ap.get("WpaFlags", 0)
    if rsn & 0x400:
        return "wpa3-personal"
    if rsn & 0x100:
        return "wpa2-personal"
    if (rsn | wpa) & (0x200 | 0x2000):
        return "enterprise"
    if not (rsn or wpa or ap.get("Flags", 0) & 0x01):
        return "open"
    return "unsupported"


def _usable_address(config: dict) -> bool:
    for entry in config.get("AddressData", []):
        addr = ipaddress.ip_address(entry["address"].value)
        if not (addr.is_unspecified or addr.is_link_local or addr.is_loopback or addr.is_multicast):
            return True
    return False


def _rejected(reason: str) -> dict:
    return {"result": "rejected", "reason": reason}


async def _wait_for_change(event: asyncio.Event, timeout: float) -> bool:
    try:
        async with asyncio.timeout(timeout):
            await event.wait()
    except TimeoutError:
        return False
    return True
