import pytest

from app import create_app


@pytest.mark.parametrize(("route", "status"), [
    ("/healthz", "ok"),
    ("/livez", "ok"),
    ("/readyz", "ready"),
])
def test_health_endpoints(route, status):
    response = create_app().test_client().get(route)
    assert response.status_code == 200
    assert response.json == {"status": status}
