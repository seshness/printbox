"""Async dbus-next transport for NetworkManager, using explicit wire signatures."""

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dbus_next import Variant


Settings = dict[str, dict[str, "Variant"]]
NM = "org.freedesktop.NetworkManager"
ROOT = "/org/freedesktop/NetworkManager"
SETTINGS = NM + ".Settings"
SETTINGS_PATH = ROOT + "/Settings"
PROFILE = SETTINGS + ".Connection"
DEVICE = NM + ".Device"
WIRELESS = DEVICE + ".Wireless"
AP = NM + ".AccessPoint"
ACTIVE = NM + ".Connection.Active"
PROPERTIES = "org.freedesktop.DBus.Properties"
DBUS = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
NONE = "/"
RPC_TIMEOUT = 5

VANISHED = {DBUS + ".Error.UnknownObject", DBUS + ".Error.UnknownMethod"}


class NetworkError(Exception):
    """A D-Bus error name without the remote message text."""

    def __init__(self, name: str):
        self.name = name

    @property
    def denied(self) -> bool:
        return self.name.rsplit(".", 1)[-1] in {
            "AccessDenied", "PermissionDenied", "NotAuthorized",
        }


class NetworkBus:
    def __init__(self):
        self.changed = asyncio.Event()
        self.bus_id = ""
        self._bus = None

    def wake(self) -> None:
        self.changed.set()
        self.changed = asyncio.Event()

    async def start(self) -> None:
        if self._bus is not None and self._bus.connected:
            return
        from dbus_next import BusType
        from dbus_next.aio import MessageBus
        from dbus_next.errors import AuthError

        self.close()
        try:
            bus = MessageBus(bus_type=BusType.SYSTEM)
            self._bus = bus
            async with asyncio.timeout(RPC_TIMEOUT):
                await bus.connect()
            bus.add_message_handler(self._signal)
            for match in (
                f"type='signal',sender='{NM}',path_namespace='{ROOT}'",
                f"type='signal',sender='{DBUS}',interface='{DBUS}',"
                f"member='NameOwnerChanged',arg0='{NM}'",
            ):
                await self.call(DBUS, DBUS_PATH, DBUS, "AddMatch", "s", (match,))
            self.bus_id, = await self.call(DBUS, DBUS_PATH, DBUS, "GetId")
        except (NetworkError, asyncio.CancelledError):
            self.close()
            raise
        except (AuthError, TimeoutError, OSError, EOFError, ValueError):
            self.close()
            raise NetworkError("bus_unavailable") from None

    def close(self) -> None:
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
            self.wake()
        self.bus_id = ""

    def _signal(self, message) -> None:
        from dbus_next import MessageType

        if message.message_type == MessageType.SIGNAL:
            self.wake()

    async def owner(self) -> str:
        if not self.bus_id:
            raise NetworkError("bus_unavailable")
        owner, = await self.call(DBUS, DBUS_PATH, DBUS, "GetNameOwner", "s", (NM,))
        return owner

    async def call(
        self, owner: str, path: str, interface: str, method: str,
        signature: str = "", args: tuple = (),
    ) -> list:
        from dbus_next import Message, MessageType

        if self._bus is None or not self._bus.connected:
            raise NetworkError("bus_unavailable")
        try:
            async with asyncio.timeout(RPC_TIMEOUT):
                reply = await self._bus.call(Message(
                    destination=owner, path=path, interface=interface,
                    member=method, signature=signature, body=list(args),
                ))
        except TimeoutError:
            raise NetworkError("bus_timeout") from None
        except (OSError, EOFError):
            raise NetworkError("bus_unavailable") from None
        if reply.message_type == MessageType.ERROR:
            if reply.error_name in {DBUS + ".Error.NoReply", DBUS + ".Error.Timeout"}:
                raise NetworkError("bus_timeout")
            raise NetworkError(reply.error_name)
        return reply.body

    async def properties(self, owner: str, path: str, interface: str) -> dict:
        if path == NONE:
            return {}
        try:
            properties, = await self.call(owner, path, PROPERTIES, "GetAll", "s", (interface,))
        except NetworkError as exc:
            if exc.name in VANISHED:
                return {}
            raise
        return {key: value.value for key, value in properties.items()}

    async def device(self, owner: str, interface: str) -> str:
        try:
            path, = await self.call(owner, ROOT, NM, "GetDeviceByIpIface", "s", (interface,))
        except NetworkError as exc:
            if exc.name == NM + ".UnknownDevice":
                return NONE
            raise
        return path

    async def profile(self, owner: str, uuid: str) -> str:
        try:
            path, = await self.call(owner, SETTINGS_PATH, SETTINGS, "GetConnectionByUuid", "s", (uuid,))
        except NetworkError as exc:
            if exc.name == SETTINGS + ".InvalidConnection":
                return NONE
            raise
        return path

    async def priority(self, owner: str, interface: str, ssid: bytes) -> int:
        # Keep earlier profiles selectable while preferring the newly verified credentials.
        paths, = await self.call(owner, SETTINGS_PATH, SETTINGS, "ListConnections")
        priority = 100
        for path in paths:
            try:
                settings, = await self.call(owner, path, PROFILE, "GetSettings")
            except NetworkError as exc:
                if exc.name in VANISHED or exc.denied:
                    continue
                raise
            connection = settings.get("connection", {})
            wireless = settings.get("802-11-wireless", {})
            if (
                _value(connection, "autoconnect", True)
                and not _value(connection, "permissions", [])
                and _value(connection, "interface-name", "") in ("", interface)
                and _value(wireless, "mode", "infrastructure") == "infrastructure"
                and _value(wireless, "ssid") == ssid
            ):
                priority = max(priority, _value(connection, "autoconnect-priority", 0) + 1)
        return min(priority, 999)

    @staticmethod
    def variant(signature: str, value) -> "Variant":
        from dbus_next import Variant

        return Variant(signature, value)


def _value(settings: dict, name: str, default=None):
    return settings[name].value if name in settings else default


def candidate_settings(
    variant: Callable[[str, object], "Variant"],
    uuid: str,
    ssid: bytes,
    password: str,
    security: str,
    hidden: bool,
    priority: int,
) -> Settings:
    security_settings = {
        "key-mgmt": variant("s", "sae" if security == "wpa3-personal" else "wpa-psk"),
        "proto": variant("as", ["rsn"]),
        "psk": variant("s", password),
        "psk-flags": variant("u", 0),
    }
    if security == "wpa3-personal":
        security_settings["pmf"] = variant("i", 3)  # required
    return {
        "connection": {
            "id": variant("s", f"Print Appliance Wi-Fi {uuid}"),
            "uuid": variant("s", uuid),
            "type": variant("s", "802-11-wireless"),
            "autoconnect": variant("b", False),
            "autoconnect-priority": variant("i", priority),
            "autoconnect-retries": variant("i", 0),
        },
        "802-11-wireless": {
            "ssid": variant("ay", ssid),
            "mode": variant("s", "infrastructure"),
            "hidden": variant("b", hidden),
        },
        "802-11-wireless-security": security_settings,
        "ipv4": {"method": variant("s", "auto")},
        "ipv6": {"method": variant("s", "auto")},
    }
