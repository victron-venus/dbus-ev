# Load only the dependencies for the selected backend.
# pylint: disable=import-outside-toplevel
"""Entry point: HA <-> D-Bus EV bridge."""

import argparse
import logging
import os
import signal
import sys
import time

from dbus_ev import config
from dbus_ev.ha_client import HaClient, HaEntities
from dbus_ev.service import VEDBUS_AVAILABLE, EVEvices
from dbus_ev.worker import PollWorker

logger = logging.getLogger("dbus-ev")

# Re-export from service for tests that import VEHICLE_PROPS from main.
VEHICLE_PROPS = EVEvices.VEHICLE_PROPS


def _now() -> float:
    return time.monotonic()


def _write_heartbeat() -> None:
    try:
        os.makedirs(os.path.dirname(config.HEARTBEAT_FILE), exist_ok=True)
        with open(config.HEARTBEAT_FILE, "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))
    except OSError as exc:  # /run may be read-only off-device
        logger.debug("heartbeat write failed: %s", exc)


def _setup_logging(debug: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        stream=sys.stdout,
    )


class App:
    """HA <-> D-Bus bridge controller."""

    def __init__(
        self,
        client,
        services: EVEvices,
        *,
        charger=None,
        mqtt=None,
        ocpp=None,
        snapshot_reader=None,
    ) -> None:
        self.client = client
        # An explicitly nonblocking cache reader can run on the GLib thread.
        # Network-backed poll methods still belong to PollWorker.
        self.snapshot_reader = snapshot_reader
        self.services = services
        self.last_ok_time: float | None = None
        self.loop_interval_ms = max(250, int(config.POLL_INTERVAL * 1000))
        self.worker: PollWorker | None = None
        self.charger = charger
        self.mqtt = mqtt
        # LAN reader for the OCPP proxy; owns the charger measurements when set.
        self.ocpp = ocpp
        self.latest_snapshot = {"ok": False}
        self.stale_timeout = (
            config.MERCEDES_STALE_TIMEOUT
            if config.DATA_SOURCE == "mercedes"
            else config.SENSOR_STALE_TIMEOUT
        )
        if config.DATA_SOURCE == "evcc":
            self.stale_timeout = config.EVCC_STALE_TIMEOUT
        if config.DATA_SOURCE in ("mercedes", "evcc"):
            self.loop_interval_ms = 1000

    def shutdown(self) -> None:
        if self.worker is not None:
            self.worker.stop()
        else:
            self.client.close()
        if self.mqtt:
            self.mqtt.close()
        if self.ocpp:
            self.ocpp.close()

    # --- main cycle ----------------------------------------------------------
    def tick(self) -> bool:
        if self.worker is not None:
            # The main loop keeps checking freshness even while HA is slow.
            self._update_connected()
            self._update_outputs()
            self.worker.poll(self.apply_snapshot)
            _write_heartbeat()
            return True
        started_at = _now()
        read_snapshot = self.snapshot_reader or self.client.poll
        return self.apply_snapshot(dict(read_snapshot(), _sample_started_at=started_at))

    def _update_connected(self) -> None:
        self.services.set_connected(
            self.last_ok_time is not None and 0 <= (_now() - self.last_ok_time) < self.stale_timeout
        )

    def _update_outputs(self):
        snapshot = dict(self.latest_snapshot)
        snapshot["ok"] = bool(
            snapshot.get("ok")
            and self.last_ok_time is not None
            and 0 <= _now() - self.last_ok_time < self.stale_timeout
        )
        if self.mqtt:
            self.mqtt.tick(snapshot)
        if self.charger and self.ocpp:
            # One writer per measurement path: the proxy snapshot owns the
            # charger values, the vehicle snapshot feeds the EV service only.
            self.charger.update_ocpp(self.ocpp.snapshot())
        elif self.charger:
            self.charger.update(
                snapshot,
                self.mqtt.meter() if self.mqtt else None,
                require_meter=config.CERBO_METER_INSTANCE is not None,
            )

    def apply_snapshot(self, snapshot) -> bool:
        """Publish a completed poll on the main loop; dry-run stays synchronous."""
        now = _now()
        started_at = snapshot.get(
            "_source_sample_started_at", snapshot.get("_sample_started_at", now)
        )
        now_ok = bool(
            snapshot["ok"] and started_at is not None and 0 <= now - started_at < self.stale_timeout
        )
        if now_ok:
            self.last_ok_time = started_at
        elif config.DATA_SOURCE in ("mercedes", "evcc"):
            self.last_ok_time = None
        self.latest_snapshot = dict(snapshot, ok=now_ok)
        self._update_connected()
        self._update_outputs()

        if now_ok:
            self.services.update_soc(snapshot.get("soc"))
            self.services.update_target_soc(snapshot.get("target_soc"))
            self.services.update_vin(snapshot.get("vin"))
            # Prefer the live sensor, then a legacy numeric literal, then the
            # configured static capacity. Decimal literals are valid too.
            battery_capacity = snapshot.get("battery_capacity")
            if battery_capacity is None:
                try:
                    battery_capacity = float(config.HA_BATTERY_CAPACITY_ENTITY)
                except (TypeError, ValueError):
                    battery_capacity = config.BATTERY_CAPACITY_KWH
            self.services.update_battery_capacity(battery_capacity)
            self.services.update_charging_state(snapshot.get("charging_state"))
            self.services.update_odometer(snapshot.get("odometer"))
            self.services.update_range_to_go(snapshot.get("range_to_go"))
            self.services.update_latitude(snapshot.get("latitude"))
            self.services.update_longitude(snapshot.get("longitude"))
            self.services.update_at_site(snapshot.get("at_site"))
            power = snapshot.get("power")
            self.services.update_ac_power(power)

        _write_heartbeat()
        return True


def check_charger_owner(charger_enabled: bool, snapshot_url: str) -> None:
    """Refuse two writers on the same charger measurement paths."""
    if charger_enabled and snapshot_url:
        raise ValueError(
            "CHARGER_ENABLED and OCPP_SNAPSHOT_URL both publish charger measurements; "
            "enable only one of them"
        )


def build_app() -> App:
    if config.DATA_SOURCE == "mercedes":
        from dbus_ev.mercedes.client import MercedesClient

        client = MercedesClient(
            vin=config.MERCEDES_VIN,
            region=config.MERCEDES_REGION,
            token_file=config.MERCEDES_TOKEN_FILE,
            credentials_file=config.MERCEDES_CREDENTIALS_FILE,
            stale_timeout=config.MERCEDES_STALE_TIMEOUT,
            capacity=config.BATTERY_CAPACITY_KWH,
            home=(config.HOME_LATITUDE, config.HOME_LONGITUDE, config.HOME_RADIUS_METERS),
        )
    elif config.DATA_SOURCE == "ha":
        client = _build_ha_client()
    elif config.DATA_SOURCE == "evcc":
        from dbus_ev.providers.evcc import EvccClient

        client = EvccClient(
            binary=config.EVCC_BINARY,
            config_file=config.EVCC_CONFIG_FILE,
            state_file=config.EVCC_STATE_FILE,
            interval=config.EVCC_POLL_INTERVAL,
            stale_timeout=config.EVCC_STALE_TIMEOUT,
            capacity=config.BATTERY_CAPACITY_KWH,
            home=(config.HOME_LATITUDE, config.HOME_LONGITUDE, config.HOME_RADIUS_METERS),
        )
    else:
        raise ValueError("DATA_SOURCE must be 'ha', 'mercedes' or 'evcc'")
    if config.CHARGER_ENABLED and config.DATA_SOURCE == "ha":
        raise ValueError("The integrated charger requires DATA_SOURCE='mercedes' or 'evcc'")
    mqtt = None
    if config.HA_MQTT_ENABLED or config.CERBO_METER_INSTANCE is not None:
        from dbus_ev.cerbo_mqtt import CerboMqtt

        mqtt = CerboMqtt(
            host=config.CERBO_MQTT_HOST,
            port=config.CERBO_MQTT_PORT,
            portal=config.CERBO_PORTAL_ID,
            publish_ha=config.HA_MQTT_ENABLED,
            meter_instance=config.CERBO_METER_INSTANCE,
            meter_ttl=config.CERBO_METER_TTL,
            username=config.CERBO_MQTT_USERNAME,
            password=config.CERBO_MQTT_PASSWORD,
            source=config.DATA_SOURCE,
            vehicle_id=config.BUS_SUFFIX,
        )
    charger = None
    check_charger_owner(config.CHARGER_ENABLED, config.OCPP_SNAPSHOT_URL)
    ocpp = None
    if config.OCPP_SNAPSHOT_URL:
        from dbus_ev.ocpp_snapshot import OcppSnapshotClient

        ocpp = OcppSnapshotClient(
            config.OCPP_SNAPSHOT_URL,
            ttl=config.OCPP_SNAPSHOT_TTL,
            interval=config.OCPP_SNAPSHOT_INTERVAL,
            timeout=config.OCPP_SNAPSHOT_TIMEOUT,
        )
    if config.CHARGER_ENABLED or ocpp is not None:
        from dbus_ev.charger import Charger

        connection = (
            "OCPP proxy (LAN)" if ocpp is not None else f"{config.DATA_SOURCE} / local meter"
        )
        charger = Charger(
            instance=config.EVCHARGER_INSTANCE,
            version=config.SOFTWARE_VERSION,
            bus_suffix=config.CHARGER_BUS_SUFFIX,
            phases=config.CHARGER_PHASES,
            name=config.CHARGER_NAME,
            connection=connection,
            ocpp_endpoint=config.OCPP_ENDPOINT,
            meter_max_age=config.OCPP_METER_MAX_AGE,
        )
    services = EVEvices(
        ev_instance=config.DEVICE_INSTANCE,
        version=config.SOFTWARE_VERSION,
        product_name=config.PRODUCT_NAME,
        product_id=config.PRODUCT_ID,
        connection=f"evcharger:{config.EVCHARGER_INSTANCE}",
        bus_suffix=config.BUS_SUFFIX,
    )
    return App(
        client,
        services,
        charger=charger,
        mqtt=mqtt,
        ocpp=ocpp,
        snapshot_reader=client.cached_snapshot if config.DATA_SOURCE == "mercedes" else None,
    )


def _build_ha_client():
    return HaClient(
        base_url=config.HA_URL,
        token=config.HA_TOKEN,
        entities=HaEntities(
            soc=config.HA_SOC_ENTITY,
            target_soc=config.HA_TARGET_SOC_ENTITY,
            vin=config.HA_VIN_ENTITY,
            battery_capacity=config.HA_BATTERY_CAPACITY_ENTITY,
            charging_state=config.HA_CHARGING_STATE_ENTITY,
            odometer=config.HA_ODOMETER_ENTITY,
            range_to_go=config.HA_RANGE_TO_GO_ENTITY,
            latitude=config.HA_LATITUDE_ENTITY,
            longitude=config.HA_LONGITUDE_ENTITY,
            at_site=config.HA_AT_SITE_ENTITY,
            current=config.HA_CURRENT_ENTITY,
            power=config.HA_POWER_ENTITY,
        ),
        timeout=config.HA_TIMEOUT,
    )


def serve(app: App) -> None:
    from gi.repository import GLib  # pylint: disable=C0415  # provided by Venus OS python env

    if hasattr(app.client, "start"):
        app.client.start()
    if app.mqtt:
        app.mqtt.start()
    if app.ocpp:
        app.ocpp.start()
    if app.snapshot_reader is None:
        app.worker = PollWorker(app.client, GLib.idle_add)
    GLib.timeout_add(app.loop_interval_ms, app.tick)
    mainloop = GLib.MainLoop()

    def _stop(*_args):
        logger.info("Shutting down")
        app.shutdown()
        mainloop.quit()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    logger.info("dbus-ev %s started", config.SOFTWARE_VERSION)
    mainloop.run()


def main() -> int:
    parser = argparse.ArgumentParser(description="HA EV system -> Venus OS D-Bus bridge")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run one control cycle against a NullDbusService and exit",
    )
    args = parser.parse_args()
    _setup_logging(args.debug)

    if args.dry_run:
        app = build_app()
        app.tick()
        # Print the EV service properties
        for prop in VEHICLE_PROPS:
            value = app.services.ev.get(prop, None)
            print(prop, value)
        return 0

    if not VEDBUS_AVAILABLE:
        logger.error("vedbus/dbus not available - run on the Cerbo GX")
        return 1
    from dbus.mainloop.glib import DBusGMainLoop  # pylint: disable=C0415

    # Must run before any VeDbusService is created (services export onto the
    # default main loop).
    DBusGMainLoop(set_as_default=True)
    serve(build_app())
    return 0


if __name__ == "__main__":
    sys.exit(main())
