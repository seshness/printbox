"""Read the local Tailscale backend state without probing a remote peer."""

import asyncio
import json


def tailnet_health(status):
    state = {
        "Stopped": "stopped",
        "NeedsLogin": "needs_authentication",
        "NeedsMachineAuth": "needs_authentication",
        "Starting": "starting",
        "Running": "running",
        "NoState": "stopped",
    }.get(status.get("BackendState"), "unknown")
    return {"state": state, "peer": "unknown"}


async def monitor():
    try:
        process = await asyncio.create_subprocess_exec(
            "/usr/bin/tailscale", "status", "--json", "--peers=false",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        return {"state": "stopped", "peer": "unknown"}
    try:
        output, _ = await asyncio.wait_for(process.communicate(), timeout=5)
    except (TimeoutError, asyncio.CancelledError):
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.communicate()
        if asyncio.current_task().cancelling():
            raise
        return {"state": "unknown", "peer": "unknown"}
    try:
        status = json.loads(output)
    except ValueError:
        return {"state": "stopped" if process.returncode else "unknown", "peer": "unknown"}
    return tailnet_health(status) if isinstance(status, dict) else {"state": "unknown", "peer": "unknown"}
