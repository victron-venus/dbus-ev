"""LAN reads of the OCPP proxy snapshot and their charger projection."""

import logging
from datetime import UTC, datetime

import pytest

from dbus_ev import charger as charger_module
from dbus_ev import config, main
from dbus_ev.charger import Charger
from dbus_ev.ocpp_snapshot import OcppSnapshotClient

URL = "http://10.0.0.58:30901/snapshot"

SNAPSHOT = {
    "chargePoint": True,
    "status": "Charging",
    "meter": {
        "Power.Active.Import": {"value": 4180.5, "unit": "W"},
        "Energy.Active.Import.Register": {"value": 313014, "unit": "Wh"},
        "Current.Import.Phase.L1": {"value": 18.2, "unit": "A"},
        "Voltage.Phase.L1": {"value": 229.8, "unit": "V"},
    },
}


class Clock:
    """Monotonic clock a test can move forward."""

    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


def make_client(fetch, clock=None, ttl=15.0):
    return OcppSnapshotClient(
        URL, ttl=ttl, interval=5.0, retry_delay=0.0, fetch=fetch, clock=clock or Clock()
    )


@pytest.fixture(name="charger")
def make_charger():
    return Charger(instance=40, version="test", bus_suffix="charger")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        (None, ""),
        ("   ", ""),
        (URL, URL),
        (" https://proxy.example.test/snapshot ", "https://proxy.example.test/snapshot"),
        ("http://192.0.2.10:9000/snapshot", "http://192.0.2.10:9000/snapshot"),
    ],
)
def test_normalize_snapshot_url_accepts_http(raw, expected):
    assert config.normalize_ocpp_snapshot_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "ws://192.0.2.10:9000/state",
        "192.0.2.10:9000/snapshot",
        "http://",
        "http:///snapshot",
        "http://user:secret@192.0.2.10/snapshot",
        "http://192.0.2.10/snapshot?token=secret",
        "http://192.0.2.10/snapshot#fragment",
        "http://192.0.2.10:99999/snapshot",
        "http://" + "a" * 300,
    ],
)
def test_normalize_snapshot_url_rejects_unsafe_values(raw):
    assert config.normalize_ocpp_snapshot_url(raw) == ""


def test_snapshot_url_defaults_to_unset():
    assert config.OCPP_SNAPSHOT_URL == ""


def test_fresh_snapshot_is_returned_and_expires():
    clock = Clock()
    client = make_client(lambda: SNAPSHOT, clock=clock, ttl=15.0)
    assert client.snapshot() is None

    assert client.poll() is True
    assert client.snapshot()["status"] == "Charging"

    clock.now += 14.0
    assert client.snapshot() is not None

    clock.now += 2.0
    assert client.snapshot() is None


def test_repeated_failures_log_once_and_recover(caplog):
    clock = Clock()
    calls = {"fail": True}

    def fetch():
        if calls["fail"]:
            raise OSError("proxy unreachable")
        return SNAPSHOT

    client = make_client(fetch, clock=clock)
    with caplog.at_level("INFO"):
        for _ in range(3):
            assert client.poll() is False
        warnings = [
            record
            for record in caplog.records
            if record.levelno == logging.WARNING and "unavailable" in record.getMessage()
        ]
        assert len(warnings) == 1

        calls["fail"] = False
        assert client.poll() is True
        assert any("recovered" in record.getMessage() for record in caplog.records)
    assert client.snapshot()["status"] == "Charging"


def test_a_transient_timeout_is_retried_without_a_warning(caplog):
    calls = {"count": 0}

    def fetch():
        calls["count"] += 1
        if calls["count"] == 1:
            raise TimeoutError("timed out")
        return SNAPSHOT

    client = make_client(fetch)
    with caplog.at_level("INFO"):
        assert client.poll() is True
    assert calls["count"] == 2
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert client.snapshot()["status"] == "Charging"


def test_a_persistent_failure_logs_once_after_the_retry(caplog):
    calls = {"count": 0}

    def fetch():
        calls["count"] += 1
        raise TimeoutError("timed out")

    client = make_client(fetch)
    with caplog.at_level("INFO"):
        assert client.poll() is False
        assert client.poll() is False
    assert calls["count"] == 4
    warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "unavailable" in r.getMessage()
    ]
    assert len(warnings) == 1
    assert "timed out" in warnings[0].getMessage()


def test_last_values_survive_a_failed_poll_within_the_ttl():
    clock = Clock()
    state = {"fail": False}

    def fetch():
        if state["fail"]:
            raise TimeoutError("timed out")
        return SNAPSHOT

    client = make_client(fetch, clock=clock, ttl=15.0)
    assert client.poll() is True

    state["fail"] = True
    clock.now += 5.0
    assert client.poll() is False
    assert client.snapshot()["status"] == "Charging"

    clock.now += 11.0
    assert client.snapshot() is None


def test_non_object_payload_is_rejected():
    client = make_client(lambda: ["not", "an", "object"])
    assert client.poll() is False
    assert client.snapshot() is None


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("Available", 1),
        ("Preparing", 1),
        ("Reserved", 1),
        ("SuspendedEV", 1),
        ("SuspendedEVSE", 1),
        ("Finishing", 3),
        ("Unavailable", 0),
        ("Faulted", 0),
    ],
)
def test_status_mapping_follows_the_venus_enum(charger, status, expected):
    charger.update_ocpp(
        dict(SNAPSHOT, status=status, meter={"Power.Active.Import": {"value": 0, "unit": "W"}})
    )
    assert charger.service.svc["/Status"] == expected


def test_power_overrides_a_stale_idle_status(charger):
    charger.update_ocpp(dict(SNAPSHOT, status="Available"))

    assert charger.service.svc["/Status"] == 2


def test_charging_status_without_power_still_reports_charging(charger):
    charger.update_ocpp({"chargePoint": True, "status": "Charging"})
    assert charger.service.svc["/Status"] == 2
    assert charger.service.svc["/Ac/Power"] is None


def test_snapshot_values_are_projected_in_venus_units(charger):
    charger.update_ocpp(SNAPSHOT)

    svc = charger.service.svc
    assert svc["/Connected"] == 1
    assert svc["/Ac/Power"] == 4180.5
    assert svc["/Ac/L1/Power"] == 4180.5  # phase value absent: total is used
    assert svc["/Current"] == 18.2
    assert svc["/Ac/L1/Current"] == 18.2
    assert svc["/Ac/L1/Voltage"] == 229.8
    assert svc["/Ac/Energy/Forward"] == 313.014  # Wh -> kWh


def test_an_idle_charge_point_publishes_a_measured_zero(charger):
    charger.update_ocpp({"chargePoint": True, "idle": True, "status": "Available", "meter": {}})

    svc = charger.service.svc
    assert svc["/Ac/Power"] == 0
    assert svc["/Ac/L1/Power"] == 0
    assert svc["/Status"] == 1


def test_an_idle_charge_point_ignores_the_last_session_power(charger):
    charger.update_ocpp(dict(SNAPSHOT, idle=False))
    assert charger.service.svc["/Ac/Power"] == 4180.5

    charger.update_ocpp(dict(SNAPSHOT, idle=True, status="Finishing"))

    assert charger.service.svc["/Ac/Power"] == 0
    assert charger.service.svc["/Ac/L1/Power"] == 0


def test_a_flowing_status_without_a_meter_reading_stays_unknown(charger):
    charger.update_ocpp({"chargePoint": True, "idle": True, "status": "Charging", "meter": {}})

    assert charger.service.svc["/Ac/Power"] is None
    assert charger.service.svc["/Ac/L1/Power"] is None


def _freeze_clock(monkeypatch, stamp="2026-12-09T22:00:00Z"):
    fixed = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    monkeypatch.setattr(charger_module, "_now", fixed.timestamp)


def test_a_stale_meter_frame_is_not_published_while_charging(charger, monkeypatch):
    _freeze_clock(monkeypatch)

    charger.update_ocpp(
        dict(SNAPSHOT, meterUpdatedAt="2026-12-09T21:55:00Z", transactionId=7, idle=False)
    )

    svc = charger.service.svc
    assert svc["/Ac/Power"] is None
    assert svc["/Ac/L1/Power"] is None
    assert svc["/Current"] is None
    assert svc["/Status"] == 2


def test_a_fresh_meter_frame_is_published_while_charging(charger, monkeypatch):
    _freeze_clock(monkeypatch)

    charger.update_ocpp(
        dict(SNAPSHOT, meterUpdatedAt="2026-12-09T21:59:30Z", transactionId=7, idle=False)
    )

    assert charger.service.svc["/Ac/Power"] == 4180.5
    assert charger.service.svc["/Current"] == 18.2


def test_a_meter_frame_without_a_timestamp_is_published(charger, monkeypatch):
    _freeze_clock(monkeypatch)

    charger.update_ocpp(dict(SNAPSHOT, transactionId=7, idle=False))

    assert charger.service.svc["/Ac/Power"] == 4180.5


@pytest.mark.parametrize("status", ["SuspendedEV", "SuspendedEVSE"])
def test_a_stale_frame_still_publishes_zero_for_a_suspended_status(charger, monkeypatch, status):
    _freeze_clock(monkeypatch)

    charger.update_ocpp(
        {
            "chargePoint": True,
            "idle": False,
            "status": status,
            "transactionId": 7,
            "meterUpdatedAt": "2026-12-09T21:55:00Z",
            "meter": {
                "Power.Active.Import": {"value": 4180.5, "unit": "W"},
                "Current.Import": {"value": 18.2, "unit": "A"},
                "Voltage": {"value": 229.8, "unit": "V"},
            },
        }
    )

    svc = charger.service.svc
    assert svc["/Ac/Power"] == 0
    assert svc["/Ac/L1/Power"] == 0
    # The old frame cannot keep current and voltage alive either.
    assert svc["/Current"] is None
    assert svc["/Ac/L1/Voltage"] is None


@pytest.mark.parametrize("status", ["SuspendedEV", "SuspendedEVSE"])
def test_a_suspended_status_without_a_meter_reading_publishes_zero(charger, status):
    # The cable stays attached and the transaction stays open, but no current
    # flows. A missing reading is a zero load, not a missing meter.
    charger.update_ocpp(
        {"chargePoint": True, "idle": False, "status": status, "meter": {}, "transactionId": 7}
    )

    svc = charger.service.svc
    assert svc["/Ac/Power"] == 0
    assert svc["/Ac/L1/Power"] == 0
    assert svc["/Status"] == 1


def test_missing_measurands_stay_unknown_instead_of_zero(charger):
    charger.update_ocpp({"chargePoint": True, "status": "Charging", "meter": {}})

    svc = charger.service.svc
    assert svc["/Ac/Power"] is None
    assert svc["/Ac/L1/Power"] is None
    assert svc["/Current"] is None
    assert svc["/Ac/Energy/Forward"] is None


def test_a_lower_energy_register_is_ignored(charger):
    charger.update_ocpp(SNAPSHOT)
    assert charger.service.svc["/Ac/Energy/Forward"] == 313.014

    older = dict(SNAPSHOT, meter={"Energy.Active.Import.Register": {"value": 1000, "unit": "Wh"}})
    charger.update_ocpp(older)
    assert charger.service.svc["/Ac/Energy/Forward"] == 313.014


def test_unknown_energy_unit_is_not_invented(charger):
    snapshot = {
        "chargePoint": True,
        "meter": {"Energy.Active.Import.Register": {"value": 5, "unit": "MJ"}},
    }
    charger.update_ocpp(snapshot)
    assert charger.service.svc["/Ac/Energy/Forward"] is None


def test_expired_snapshot_clears_the_projection(charger):
    charger.update_ocpp(SNAPSHOT)
    assert charger.service.svc["/Ac/Power"] == 4180.5

    charger.update_ocpp(None)

    svc = charger.service.svc
    assert svc["/Connected"] == 0
    assert svc["/Status"] == 0
    assert svc["/Ac/Power"] is None
    assert svc["/Current"] is None
    assert svc["/Ac/L1/Voltage"] is None
    assert svc["/Ac/Energy/Forward"] is None


def test_disconnected_charge_point_clears_the_projection(charger):
    charger.update_ocpp(dict(SNAPSHOT, chargePoint=False, status="Available"))
    assert charger.service.svc["/Connected"] == 0
    assert charger.service.svc["/Ac/Power"] is None


@pytest.mark.parametrize(("enabled", "url"), [(False, URL), (True, ""), (False, "")])
def test_a_single_charger_owner_is_accepted(enabled, url):
    main.check_charger_owner(enabled, url)


def test_two_charger_writers_are_refused():
    with pytest.raises(ValueError, match="only one"):
        main.check_charger_owner(True, URL)
