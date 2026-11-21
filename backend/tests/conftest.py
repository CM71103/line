import os
import sys

import pytest

os.environ.setdefault("EMBEDDINGS", "0")   # tests stay deterministic: BM25-only recall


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
