import pytest

from agentdesk import events
from agentdesk.stack import Stack


@pytest.fixture(autouse=True)
def log():
    events.sink = []
    yield events.sink
    events.sink = None


@pytest.fixture
def stack():
    return Stack()
