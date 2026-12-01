
import sys

from pathlib import Path
from threading import Thread

import pytest

from werkzeug.serving import make_server


TESTS_DIRECTORY = Path(__file__).resolve().parents[1]

if str(TESTS_DIRECTORY) not in sys.path:

    sys.path.insert(
        0,
        str(TESTS_DIRECTORY)
    )


from test_dependency_service import (
    app,
    students
)


@pytest.fixture
def live_server(app):

    server = make_server(

        "127.0.0.1",

        0,

        app,

        threaded=True

    )

    thread = Thread(
        target=server.serve_forever,
        daemon=True
    )

    thread.start()

    try:

        yield (
            f"http://127.0.0.1:{server.server_port}"
        )

    finally:

        server.shutdown()

        thread.join(timeout=10)

        server.server_close()
