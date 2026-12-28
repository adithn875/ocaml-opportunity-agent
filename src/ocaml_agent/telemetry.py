"""Optional, privacy-preserving error tracking for background workers."""

import logging
import os


LOGGER = logging.getLogger(__name__)


def configure_error_tracking() -> bool:
    """Configure Sentry when a DSN is available, otherwise do nothing.

    The SDK's default exception hook reports unhandled worker failures. No
    personally identifiable information is sent by this application.
    """

    dsn = os.environ.get("SENTRY_DSN")
    if not dsn:
        return False

    try:
        import sentry_sdk
    except ImportError:
        LOGGER.warning(
            "SENTRY_DSN is set but sentry-sdk is unavailable; "
            "error tracking is disabled."
        )
        return False

    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        send_default_pii=False,
        # Local variables include request addresses that contain the bot token.
        include_local_variables=False,
        traces_sample_rate=0.0,
    )
    return True
