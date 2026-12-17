import json
import logging
from contextlib import nullcontext
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from typing import Mapping, Protocol

from app.core.config import CLOUDFLARE_WORKERS

logger = logging.getLogger("app.monitoring")


class MonitoringProvider(Protocol):
    def capture_exception(self, error: BaseException, context: Mapping[str, str]) -> None: ...

    def capture_message(self, message: str, context: Mapping[str, str]) -> None: ...

    def capture_event(self, message: str, context: Mapping[str, str]) -> None: ...


class LoggingMonitoringProvider:
    def capture_exception(self, error: BaseException, context: Mapping[str, str]) -> None:
        logger.error(
            "application_exception error_type=%s context=%s",
            type(error).__name__,
            json.dumps(dict(context), separators=(",", ":"), sort_keys=True),
        )

    def capture_message(self, message: str, context: Mapping[str, str]) -> None:
        logger.error(
            "application_alert message=%s context=%s",
            message,
            json.dumps(dict(context), separators=(",", ":"), sort_keys=True),
        )

    def capture_event(self, message: str, context: Mapping[str, str]) -> None:
        logger.info(
            "operational_event message=%s context=%s",
            message,
            json.dumps(dict(context), separators=(",", ":"), sort_keys=True),
        )


class WebhookMonitoringProvider:
    def __init__(self, url: str, token: str = ""):
        self.url = url
        self.token = token

    def _send(self, event: str, message: str, context: Mapping[str, str]) -> None:
        payload = json.dumps({
            "event": event,
            "message": message,
            "context": dict(context),
        }).encode("utf-8")
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request(self.url, data=payload, headers=headers, method="POST")
        try:
            with urlopen(request, timeout=5) as response:
                if not 200 <= response.status < 300:
                    raise RuntimeError(f"Monitoring webhook returned HTTP {response.status}.")
        except (HTTPError, URLError, TimeoutError) as exc:
            raise RuntimeError("Monitoring webhook delivery failed.") from exc

    def capture_exception(self, error: BaseException, context: Mapping[str, str]) -> None:
        self._send("exception", type(error).__name__, context)

    def capture_message(self, message: str, context: Mapping[str, str]) -> None:
        self._send("alert", message, context)

    def capture_event(self, message: str, context: Mapping[str, str]) -> None:
        self._send("operational", message, context)


_provider: MonitoringProvider = LoggingMonitoringProvider()
if CLOUDFLARE_WORKERS:
    _provider_lock = nullcontext()
else:
    from threading import RLock

    _provider_lock = RLock()


def install_monitoring_provider(provider: MonitoringProvider) -> None:
    """Install an owner-selected adapter without coupling the app to a vendor SDK."""
    global _provider
    with _provider_lock:
        _provider = provider


def report_exception(error: BaseException, context: Mapping[str, str]) -> None:
    with _provider_lock:
        provider = _provider
    try:
        provider.capture_exception(error, context)
    except Exception as monitor_error:
        logger.error("monitoring_provider_failed error_type=%s", type(monitor_error).__name__)


def report_message(message: str, context: Mapping[str, str]) -> None:
    with _provider_lock:
        provider = _provider
    try:
        provider.capture_message(message, context)
    except Exception as monitor_error:
        logger.error("monitoring_provider_failed error_type=%s", type(monitor_error).__name__)


def report_operational_event(message: str, context: Mapping[str, str]) -> None:
    with _provider_lock:
        provider = _provider
    try:
        provider.capture_event(message, context)
    except Exception as monitor_error:
        logger.error("monitoring_provider_failed error_type=%s", type(monitor_error).__name__)
