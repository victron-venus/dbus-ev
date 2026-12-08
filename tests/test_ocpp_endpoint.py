"""Validation and read-only publication of the OCPP endpoint setting."""

import pytest

from dbus_ev import config
from dbus_ev.charger import Charger
from dbus_ev.charger_service import DBUS_OCPP_ENDPOINT_PATH, EvChargerService

ENDPOINT = "ws://192.0.2.10:9000/AUTEL-MAXI"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        (None, ""),
        ("   ", ""),
        (ENDPOINT, ENDPOINT),
        (" wss://csms.example.test/charger ", "wss://csms.example.test/charger"),
        ("ws://[2001:db8::1]:9000/cp", "ws://[2001:db8::1]:9000/cp"),
        ("ws://csms.example.test", "ws://csms.example.test"),
    ],
)
def test_normalize_accepts_websocket_endpoints(raw, expected):
    assert config.normalize_ocpp_endpoint(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "http://192.0.2.10:9000/cp",
        "https://csms.example.test/cp",
        "192.0.2.10:9000",
        "ws://",
        "ws:///cp",
        "ws://user:secret@192.0.2.10/cp",
        "ws://192.0.2.10:9000/cp?token=secret",
        "ws://192.0.2.10:9000/cp#fragment",
        "ws://192.0.2.10:99999/cp",
        "ws://192.0.2.10:abc/cp",
        "ws://" + "a" * 300,
    ],
)
def test_normalize_rejects_unsafe_or_unusable_values(raw):
    assert config.normalize_ocpp_endpoint(raw) == ""


def test_endpoint_defaults_to_unset():
    assert config.OCPP_ENDPOINT == ""


def test_charger_service_publishes_the_endpoint_only_when_configured():
    with_endpoint = EvChargerService(40, "0.0.0", register=False, ocpp_endpoint=ENDPOINT)
    assert with_endpoint.svc[DBUS_OCPP_ENDPOINT_PATH] == ENDPOINT

    without_endpoint = EvChargerService(40, "0.0.0", register=False)
    assert DBUS_OCPP_ENDPOINT_PATH not in getattr(without_endpoint.svc, "items", {})


def test_charger_projection_forwards_the_endpoint():
    charger = Charger(
        instance=40,
        version="0.0.0",
        bus_suffix="charger",
        ocpp_endpoint=ENDPOINT,
    )
    assert charger.service.svc[DBUS_OCPP_ENDPOINT_PATH] == ENDPOINT
