from uuid import uuid4

import pytest

from wiki_request import docker


@pytest.fixture
def scope(request):
    name = f"Sync-test-{uuid4()}"
    try:
        docker(name, "up", "-d", "--build", "--wait")
        ids = set(docker(name, "ps", "-q").splitlines())
        assert len(ids) == 2
        yield name
        if request.node.get_closest_marker("b2"):
            assert set(docker(name, "ps", "-q").splitlines()) == ids
    finally:
        docker(name, "down")
