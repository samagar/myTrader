"""Alert delivery channels. Alert text is data: it never becomes shell or AppleScript source."""
import asyncio
import base64
import logging
import subprocess
from typing import Protocol
from urllib.parse import quote

import httpx

log = logging.getLogger(__name__)

# httpx logs every request URL at INFO, and the ntfy URL contains the secret topic.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

# The text reaches the script only through argv, so quotes and backslashes cannot break out.
APPLESCRIPT = (
    "on run argv",
    "display notification (item 2 of argv) with title (item 1 of argv)",
    "end run",
)


class Deliverable(Protocol):
    title: str
    body: str
    priority: str


class LogChannel:
    """Demo mode: an alert goes to the log and nowhere else."""

    async def deliver(self, alert: Deliverable) -> None:
        log.info("alert: %s: %s", alert.title, alert.body)


class DesktopChannel:
    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    def command(self, alert: Deliverable) -> list[str]:
        cmd = ["osascript"]
        for line in APPLESCRIPT:
            cmd += ["-e", line]
        return cmd + ["--", alert.title, alert.body]  # "--" keeps a leading "-" from being an option

    async def deliver(self, alert: Deliverable) -> None:
        # No shell; blocking call runs off the event loop.
        await asyncio.to_thread(
            subprocess.run, self.command(alert), check=True, capture_output=True, timeout=self.timeout
        )


def _header_safe(text: str) -> str:
    """HTTP headers are ASCII; ntfy accepts RFC 2047 encoded-words for anything else."""
    text = " ".join(text.split())  # no CR/LF
    if text.isascii():
        return text
    return "=?UTF-8?B?" + base64.b64encode(text.encode("utf-8")).decode("ascii") + "?="


class NtfyChannel:
    configured: bool

    def __init__(self, topic: str, timeout: float = 5.0, transport: httpx.AsyncBaseTransport | None = None):
        self._topic = topic  # a secret: never log it or put it in messages
        self.timeout = timeout
        self._transport = transport
        self.configured = bool(topic)

    async def deliver(self, alert: Deliverable) -> None:
        if not self.configured:
            return
        headers = {
            "Title": _header_safe(alert.title),
            "Priority": "urgent" if alert.priority == "critical" else "default",
        }
        async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
            resp = await client.post(
                f"https://ntfy.sh/{quote(self._topic, safe='')}",
                content=alert.body.encode("utf-8"),
                headers=headers,
            )
            resp.raise_for_status()
