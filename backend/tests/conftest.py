import os
import sys

import pytest

# Tests must NEVER touch the user's real accounts or spend their credits. The app loads the user's .env at import, so
# blank every credential here, BEFORE any test imports the app. (A test once sent real email through a real mailbox
# because it assumed email was unconfigured.)
for _name in ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD", "SMTP_HOST", "IMAP_HOST",
              "GROWW_API_KEY", "GROWW_API_SECRET", "GROWW_TOTP_TOKEN", "GROWW_TOTP_SECRET",
              "TAVILY_API_KEY", "SARVAM_API_KEY", "OPENAI_API_KEY", "COMPAT_API_KEY",
              "MEM0_URL", "MEM0_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_BEARER_TOKEN_BEDROCK"):
    os.environ[_name] = ""
os.environ.setdefault("EMBEDDINGS", "0")   # tests stay deterministic: BM25-only recall
os.environ["VOICE_LIVE_ENABLED"] = "0"


@pytest.fixture(autouse=True)
def _fresh_device_state():
    """Test files share one in-process database; device presence must not leak from one test into the next."""
    mod = sys.modules.get("app.db")
    if mod is not None:
        try:
            mod.execute("DELETE FROM devices")
        except Exception:
            pass
        dev = sys.modules.get("app.devices")
        if dev is not None:
            dev._last_active["device"] = ""
    yield
