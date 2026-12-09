"""Read queue health without requesting job names or document data."""

import asyncio

IPP_ATTRIBUTES = [
    "printer-state", "printer-state-reasons", "printer-is-accepting-jobs", "queued-job-count",
]
ATTENTION_REASONS = {
    "cover-open", "door-open", "marker-supply-empty", "media-empty", "media-jam",
    "media-needed", "offline", "shutdown", "toner-empty", "connecting-to-device",
    "paused", "spool-area-full", "unable-to-connect-to-device",
}


def queue_health(attributes):
    state = {3: "idle", 4: "processing", 5: "stopped"}.get(
        attributes.get("printer-state"), "unknown",
    )
    reasons = attributes.get("printer-state-reasons", [])
    if isinstance(reasons, str):
        reasons = [reasons]
    reasons = set(reasons)
    if attributes.get("printer-is-accepting-jobs") is False or any(
        reason.removesuffix("-error").removesuffix("-warning") in ATTENTION_REASONS
        or reason.endswith("-error") for reason in reasons
    ):
        state = "attention"
    result = {"state": state}
    depth = attributes.get("queued-job-count")
    if type(depth) is int and 0 <= depth <= 2**31 - 1:
        result["queue_depth"] = depth
    return result


def read_queue(queue):
    import cups

    try:
        conn = cups.Connection(host="/run/cups/cups.sock")
        attributes = conn.getPrinterAttributes(queue, requested_attributes=IPP_ATTRIBUTES)
        return queue_health(attributes)
    except cups.IPPError as error:
        # An explicitly absent queue is different from an unavailable scheduler.
        return {"state": "attention" if error.args[0] == 0x406 else "unknown"}
    except (OSError, RuntimeError):
        return {"state": "unknown"}


async def monitor(queue):
    return await asyncio.to_thread(read_queue, queue)
