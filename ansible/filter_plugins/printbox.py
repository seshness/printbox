"""Merge appliance settings into Debian's existing CUPS configuration."""

import re

from ansible.errors import AnsibleFilterError


ADMIN_LOCATIONS = {"/admin", "/admin/conf", "/admin/log"}
GLOBAL_OPTIONS = {
    "Port": "631",
    "Browsing": "No",
    "WebInterface": "No",
    "DefaultShared": "No",
    "DefaultPaperSize": "A4",
    "DefaultAuthType": "Basic",
    "PreserveJobFiles": "No",
    "PreserveJobHistory": "86400",
    "MaxJobs": "50",
    "ErrorPolicy": "retry-job",
    "JobRetryInterval": "60",
    "JobRetryLimit": "10",
    "LogLevel": "warn",
    "MaxLogSize": "1m",
    "PageLogFormat": "",
}
MANAGED_GLOBALS = {option.lower() for option in GLOBAL_OPTIONS} | {
    "serveralias", "sslport", "ssllisten", "listen",
}
LOCATION = re.compile(r"<Location\s+([^\s>]+)>", re.IGNORECASE)


def cups_config(config, aliases, ipv6):
    listeners = []
    lines = []
    locations = set()
    section = None
    seen_default_policy = False

    for line in config.splitlines():
        content = line.split("#", 1)[0].strip()
        key = content.split(None, 1)[0].lower() if content else ""
        value = content[len(key):].strip()
        if key == "include":
            raise AnsibleFilterError("Review unsupported cupsd.conf Include directives")
        match = LOCATION.fullmatch(content)
        if section is None and match:
            section = match[1].lower()
            if section in locations:
                raise AnsibleFilterError(f"Duplicate CUPS location {section}")
            if section not in ADMIN_LOCATIONS | {"/"}:
                raise AnsibleFilterError(f"Review custom CUPS location {section}")
            locations.add(section)
            lines.append(line)
            body = []
        elif section and section != "policy":
            if content.lower() == "</location>":
                if section in ADMIN_LOCATIONS:
                    directives = {entry.split("#", 1)[0].strip().lower() for entry in body}
                    if (
                        not {"authtype default", "require user @system"} <= directives
                        or any(entry.startswith("satisfy ") and entry != "satisfy all"
                               for entry in directives)
                    ):
                        raise AnsibleFilterError(f"Missing packaged CUPS authentication for {section}")
                lines.extend(body)
                lines.extend(("  Order deny,allow", "  Deny from all", "  Allow from localhost"))
                if section == "/":
                    lines.append("  Allow from 100.64.0.0/10")
                    if ipv6:
                        lines.append("  Allow from [fd7a:115c:a1e0::]/48")
                lines.append(line)
                section = None
            elif content.startswith("<"):
                raise AnsibleFilterError(f"Review nested access rules at CUPS location {section}")
            elif key not in {"allow", "deny", "order"}:
                body.append(line)
        elif section is None and content.lower().startswith("<policy "):
            section = "policy"
            seen_default_policy |= content.lower() == "<policy default>"
            lines.append(line)
        elif section == "policy":
            lines.append(line)
            if content.lower() == "</policy>":
                section = None
        elif key in MANAGED_GLOBALS:
            if key == "listen" and value.startswith("/"):
                listeners.append(line)
        else:
            lines.append(line)

    if section is not None or locations != ADMIN_LOCATIONS | {"/"} or not seen_default_policy:
        raise AnsibleFilterError("Expected Debian's root, admin and default policy blocks in cupsd.conf")
    if not any(
        listener.split("#", 1)[0].split()[-1] in {"/run/cups/cups.sock", "/var/run/cups/cups.sock"}
        for listener in listeners
    ):
        raise AnsibleFilterError("The packaged CUPS Unix socket is missing")

    header = [f"{key} {value}".rstrip() for key, value in GLOBAL_OPTIONS.items()]
    if aliases:
        header.append("ServerAlias " + " ".join(dict.fromkeys(aliases)))
    return "\n".join([*header, *listeners, "", "\n".join(lines).strip("\n")]) + "\n"


class FilterModule:
    def filters(self):
        return {"printbox_cups_config": cups_config}
