"""Reconcile only the explicitly requested CUPS queue."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import cups


NAME = "letters"
SOCKET = "/run/cups/cups.sock"
MODEL_STATE = Path("/etc/cups/.printbox-letters-model")
QUEUE_PPD = Path(f"/etc/cups/ppd/{NAME}.ppd")
QUEUE_ATTRIBUTES = ["device-uri", "printer-is-shared", "printer-error-policy", "media-default"]
A4_MEDIA_NAMES = ("A4", "iso_a4_210x297mm")


def lpadmin(*args):
    subprocess.run(
        ["/usr/sbin/lpadmin", "-h", SOCKET, *args], check=True,
        env={**os.environ, "CUPS_SERVER": SOCKET},
    )


def recorded_model(model):
    return f"{model}\n{hashlib.sha256(QUEUE_PPD.read_bytes()).hexdigest()}\n"


def write_model_state(contents):
    with tempfile.NamedTemporaryFile(dir=MODEL_STATE.parent, mode="w", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(contents)
            file.flush()
            temporary.replace(MODEL_STATE)
        finally:
            temporary.unlink(missing_ok=True)


def queue_attributes(connection):
    return connection.getPrinterAttributes(name=NAME, requested_attributes=QUEUE_ATTRIBUTES)


def set_media(connection, requested):
    ppd = cups.PPD(str(QUEUE_PPD))
    page_size = ppd.findOption("PageSize")
    requested_choice = "A4" if requested in A4_MEDIA_NAMES else requested
    choices = {choice["choice"] for choice in page_size.choices} if page_size else set()
    if requested_choice not in choices:
        raise ValueError(f"The letters driver does not support PageSize={requested_choice}")

    # CUPS derives the advertised IPP media default from the PPD. A CUPS
    # media-default option alone can leave the driver using its old page size.
    ipp_default = queue_attributes(connection).get("media-default")
    is_a4 = requested_choice == "A4"
    if page_size.defchoice == requested_choice and (not is_a4 or ipp_default in A4_MEDIA_NAMES):
        return False

    lpadmin("-p", NAME, "-o", f"PageSize={requested_choice}")
    ppd = cups.PPD(str(QUEUE_PPD))
    actual_choice = ppd.findOption("PageSize").defchoice
    ipp_default = queue_attributes(connection).get("media-default")
    if actual_choice != requested_choice or (is_a4 and ipp_default not in A4_MEDIA_NAMES):
        raise ValueError(f"CUPS did not apply the requested PageSize={requested_choice}")
    return True


def main(uri, model, media, *, force_driver=False, ppd_file=None):
    connection = cups.Connection(host=SOCKET)
    existing = NAME in connection.getPrinters()
    attrs = queue_attributes(connection) if existing else {}
    previous_model = MODEL_STATE.read_text() if MODEL_STATE.exists() else ""
    driver_changed = (
        force_driver or not existing or attrs.get("device-uri") != uri or not QUEUE_PPD.exists()
        or recorded_model(model) != previous_model
    )
    if driver_changed:
        driver = ["-P", ppd_file] if ppd_file else ["-m", model]
        args = ["-p", NAME, "-v", uri, *driver]
        if not existing:
            args.append("-E")  # Enable and accept jobs only when creating the queue.
        lpadmin(*args)
        attrs = queue_attributes(connection)

    media_changed = set_media(connection, media) if media else False
    options = []
    if attrs.get("printer-is-shared") is not True:
        options.extend(("-o", "printer-is-shared=true"))
    if attrs.get("printer-error-policy") != "retry-job":
        options.extend(("-o", "printer-error-policy=retry-job"))
    if options:
        lpadmin("-p", NAME, *options)

    default_changed = connection.getDefault() != NAME
    if default_changed:
        lpadmin("-d", NAME)

    attrs = queue_attributes(connection)
    if (
        attrs.get("device-uri") != uri
        or attrs.get("printer-is-shared") is not True
        or attrs.get("printer-error-policy") != "retry-job"
        or connection.getDefault() != NAME
    ):
        raise ValueError("CUPS did not apply the requested letters queue settings")

    current_model = recorded_model(model)
    if current_model != previous_model:
        write_model_state(current_model)
    print("changed" if driver_changed or media_changed or options or default_changed else "unchanged")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except ValueError as error:
        sys.exit(str(error))
