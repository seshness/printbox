"""Render validated vault entries as persistent NetworkManager profiles."""

import re
from collections.abc import Mapping, Sequence
from uuid import NAMESPACE_URL, uuid5

from ansible.errors import AnsibleFilterError

PROFILE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")
WPA2_PASSWORD = re.compile(r"(?:[ -~]{8,63}|[A-Fa-f0-9]{64})")
KEYFILE_ESCAPES = str.maketrans({
    "\\": r"\\", " ": r"\s", "\n": r"\n", "\r": r"\r", "\t": r"\t",
})
PROFILE_FIELDS = {"id", "ssid", "password", "security", "priority", "hidden"}
WIFI_ROUTE_METRIC = 1200


def wifi_keyfiles(profiles, hostname):
    if not isinstance(profiles, Sequence) or isinstance(profiles, (str, bytes)):
        raise AnsibleFilterError("printbox_wifi_profiles must be a list")

    files = []
    used_ids = set()
    for index, profile in enumerate(profiles, 1):
        if not isinstance(profile, Mapping) or profile.keys() - PROFILE_FIELDS:
            raise AnsibleFilterError(f"Wi-Fi entry {index} contains unexpected fields")
        profile_id = profile.get("id")
        if not isinstance(profile_id, str) or not PROFILE_ID.fullmatch(profile_id) or profile_id in used_ids:
            raise AnsibleFilterError(f"Wi-Fi entry {index} requires a unique profile ID")
        used_ids.add(profile_id)

        ssid = profile.get("ssid")
        if not isinstance(ssid, str) or not 1 <= len(ssid.encode("utf-8")) <= 32:
            raise AnsibleFilterError(f"Wi-Fi entry {index} requires a 1–32 byte UTF-8 SSID")
        security = profile.get("security")
        if security not in ("wpa2-personal", "wpa3-personal"):
            raise AnsibleFilterError(f"Wi-Fi entry {index} requires a supported Personal security mode")
        password = profile.get("password")
        if not isinstance(password, str) or not password or "\0" in password or (
            security == "wpa2-personal" and not WPA2_PASSWORD.fullmatch(password)
        ):
            raise AnsibleFilterError(f"Wi-Fi entry {index} requires a valid password for its security mode")
        priority = profile.get("priority", 0)
        hidden = profile.get("hidden", False)
        if (
            not isinstance(priority, int) or isinstance(priority, bool)
            or not -999 <= priority <= 999 or not isinstance(hidden, bool)
        ):
            raise AnsibleFilterError(f"Wi-Fi entry {index} requires an integer priority and boolean hidden flag")

        profile_uuid = str(uuid5(NAMESPACE_URL, f"printbox/wifi/{hostname}/{profile_id}"))
        files.append({
            "path": f"/etc/NetworkManager/system-connections/printbox-vault-{profile_id}.nmconnection",
            "uuid": profile_uuid,
            "content": keyfile(profile_id, profile_uuid, ssid, password, security, priority, hidden),
        })
    return files


def keyfile(profile_id, profile_uuid, ssid, password, security, priority, hidden):
    wpa3 = security == "wpa3-personal"
    # A byte list preserves SSIDs that look like a legacy byte list or have
    # leading whitespace. NetworkManager decodes either format.
    ssid_bytes = ";".join(str(byte) for byte in ssid.encode("utf-8")) + ";"
    return "\n".join([
        "[connection]",
        f"id=Printbox {profile_id}",
        f"uuid={profile_uuid}",
        "type=wifi",
        "autoconnect=true",
        f"autoconnect-priority={priority}",
        "autoconnect-retries=0",
        "",
        "[wifi]",
        "mode=infrastructure",
        f"ssid={ssid_bytes}",
        f"hidden={str(hidden).lower()}",
        "",
        "[wifi-security]",
        f"key-mgmt={'sae' if wpa3 else 'wpa-psk'}",
        "proto=rsn;",
        f"psk={password.translate(KEYFILE_ESCAPES)}",
        *(["pmf=3"] if wpa3 else []),
        "",
        "[ipv4]",
        "method=auto",
        f"route-metric={WIFI_ROUTE_METRIC}",
        "",
        "[ipv6]",
        "method=auto",
        f"route-metric={WIFI_ROUTE_METRIC}",
        "",
    ])


class FilterModule:
    def filters(self):
        return {"printbox_wifi_keyfiles": wifi_keyfiles}
