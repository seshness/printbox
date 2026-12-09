"""Authorize and deduplicate Wi-Fi operations within a physical setup session."""

import asyncio
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

from . import __version__
from .serial_protocol import encode, scan_frame

LOGGER = logging.getLogger(__name__)
SESSION_IDLE = 300
SESSION_LIFETIME = 900
MAX_REQUESTS = 64
MAX_SESSIONS = 128


@dataclass
class Session:
    nonce: str
    started: float
    activity: float
    requests: dict = field(default_factory=dict)
    phase: str = "open"
    last_scan: float = float("-inf")


class Controller:
    def __init__(self, network, health, clock=time.monotonic):
        self.network = network
        self.health = health
        self.clock = clock
        self.network_ready = False
        self.tx = deque(maxlen=8)
        self.session = None
        self.controller_boot = None
        self.host_boot = uuid.uuid4().hex
        self.used_nonces = set()
        self.scan = None
        self.transaction = None

    def hello(self):
        return encode("hello", role="host", software=__version__, boot_id=self.host_boot)

    def status(self):
        phase = self.session.phase if self.session else "closed"
        return encode("status", **self.health.snapshot(self.clock(), phase))

    def reset(self):
        self.end_session()
        self.tx.clear()
        self.controller_boot = None
        self.used_nonces.clear()
        self.host_boot = uuid.uuid4().hex

    def end_session(self):
        prior = self.session
        self.session = None
        if prior is None:
            return
        self.tx.clear()
        for task in (self.scan, self.transaction):
            if self.busy(task) and not task.cancelling():
                task.cancel()

    async def close(self):
        self.end_session()
        tasks = [task for task in (self.scan, self.transaction) if task is not None]
        await asyncio.gather(*tasks, return_exceptions=True)

    def expire(self):
        session = self.session
        now = self.clock()
        if session and (
            now - session.started >= SESSION_LIFETIME or now - session.activity >= SESSION_IDLE
        ):
            self.end_session()

    def receive(self, message):
        self.expire()
        message_type = message["type"]
        if message_type == "hello":
            boot = message["boot_id"]
            if self.controller_boot != boot:
                self.end_session()
                self.tx.clear()
                self.used_nonces.clear()
                self.controller_boot = boot
            self.tx.append(self.hello())
            self.tx.append(self.status())
            return

        if self.controller_boot is None:
            return
        nonce = message["session"]
        if message_type == "setup_open":
            if nonce not in self.used_nonces and len(self.used_nonces) < MAX_SESSIONS:
                self.end_session()
                now = self.clock()
                self.session = Session(nonce, now, now)
                self.used_nonces.add(nonce)
                self.tx.append(self.status())
            return

        session = self.session
        if session is None or nonce != session.nonce:
            return
        if message_type == "setup_close":
            self.end_session()
            self.tx.append(self.status())
            return

        request_id = message["id"]
        if request_id in session.requests:
            cached = session.requests[request_id]
            if cached is not None:
                self.tx.append(cached)
            return
        if len(session.requests) >= MAX_REQUESTS or session.phase == "succeeded":
            return
        if message_type == "scan_request":
            self.request_scan(session, request_id)
        elif message_type == "credentials_submit":
            self.request_credentials(session, request_id, message)

    def request_scan(self, session, request_id):
        now = self.clock()
        if (
            not self.network_ready or self.busy(self.scan) or self.busy(self.transaction)
            or now - session.last_scan < 3
        ):
            self.complete(session, request_id, scan_frame(request_id, []))
            return
        session.activity = now
        session.last_scan = now
        session.requests[request_id] = None
        self.scan = asyncio.create_task(self.run_scan(session, request_id))

    def request_credentials(self, session, request_id, message):
        if not self.network_ready or self.busy(self.transaction):
            reason = "busy" if self.network_ready else "network_unavailable"
            self.complete(session, request_id, self.rejection(request_id, reason))
            return
        scan = self.scan if self.busy(self.scan) else None
        if scan is not None and not scan.cancelling():
            scan.cancel()
        session.activity = self.clock()
        session.phase = "validating"
        session.requests[request_id] = None
        self.tx.append(self.status())
        self.transaction = asyncio.create_task(self.run_transaction(
            session, request_id, message["ssid"], message["password"],
            message["security"], message["hidden"], scan,
        ))

    @staticmethod
    def busy(task):
        return task is not None and not task.done()

    @staticmethod
    def rejection(request_id, reason):
        return encode("credentials_result", id=request_id, result="rejected", reason=reason)

    def complete(self, session, request_id, frame):
        if self.session is session:
            session.requests[request_id] = frame
            self.tx.append(frame)

    async def run_scan(self, session, request_id):
        try:
            networks = await asyncio.wait_for(self.network.scan(), timeout=22)
            frame = scan_frame(request_id, networks)
        except asyncio.CancelledError:
            self.complete(session, request_id, scan_frame(request_id, []))
            raise
        except Exception:
            LOGGER.warning("Wi-Fi scan unavailable")
            frame = scan_frame(request_id, [])
        self.complete(session, request_id, frame)

    async def run_transaction(self, session, request_id, ssid, password, security, hidden, scan):
        if scan is not None:
            await asyncio.gather(scan, return_exceptions=True)
        try:
            result = await self.network.provision(ssid, password, security, hidden)
        except Exception:
            LOGGER.warning("Wi-Fi credential transaction unavailable")
            result = {"result": "rejected", "reason": "network_unavailable"}
        if self.session is not session:
            return
        if result.get("result") == "accepted":
            session.phase = "succeeded"
            internet = result.get("internet", "unknown")
            frame = encode(
                "credentials_result", id=request_id, result="accepted",
                internet=internet if internet in ("unknown", "reachable", "degraded") else "unknown",
            )
        else:
            session.phase = "failed"
            # Translate known backend reasons and withhold free-form text.
            reason = {
                "busy": "busy",
                "activation_failed": "association_failed",
                "activation_timeout": "association_failed",
                "ip_failed": "dhcp_failed",
                "ip_timeout": "dhcp_failed",
                "recovery_pending": "rollback_failed",
                "wifi_unavailable": "network_unavailable",
                "permission_denied": "network_unavailable",
                "journal_error": "network_unavailable",
                "network_manager_error": "network_unavailable",
                "cancelled": "cancelled",
            }.get(result.get("reason"), "connection_failed")
            frame = self.rejection(request_id, reason)
        self.complete(session, request_id, frame)
