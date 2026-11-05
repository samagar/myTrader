import pytest
from fastapi.testclient import TestClient

from mytrader.api.app import create_app
from mytrader.config import load_settings


@pytest.fixture
def client():
    return TestClient(create_app(load_settings(None)))
