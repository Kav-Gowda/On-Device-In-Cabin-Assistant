import os
import sys

import cantools
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src import config  # noqa: E402


@pytest.fixture(scope="session")
def db():
    return cantools.database.load_file(config.DBC_PATH)


def make_frame(db, name, signals):
    """Build a CAN frame for `name`, filling unspecified signals with the
    message's all-zero defaults so partial payloads are convenient in tests."""
    import can
    msg = db.get_message_by_name(name)
    defaults = msg.decode(bytes(msg.length))  # valid value for every signal
    payload = {**defaults, **signals}
    return can.Message(arbitration_id=msg.frame_id,
                       data=msg.encode(payload), is_extended_id=False)
