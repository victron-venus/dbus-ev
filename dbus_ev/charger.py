"""Charger projection owned by dbus-ev, without another Mercedes client."""

import math
import time
from datetime import UTC, datetime

from .charger_service import (
    STATUS_CHARGED,
    STATUS_CHARGING,
    STATUS_CONNECTED,
    STATUS_DISCONNECTED,
    EvChargerService,
    _round_valid,
)

# OCPP 1.6 charge-point status -> Venus evcharger /Status enum.
# "Connected" means a vehicle is plugged in: SuspendedEV (the vehicle paused)
# and SuspendedEVSE (the charger paused) keep the cable attached.
# Finishing reports the session complete, which Venus names "charged".
OCPP_STATUS = {
    "available": STATUS_CONNECTED,
    "preparing": STATUS_CONNECTED,
    "reserved": STATUS_CONNECTED,
    "suspendedev": STATUS_CONNECTED,
    "suspendedevse": STATUS_CONNECTED,
    "charging": STATUS_CHARGING,
    "finishing": STATUS_CHARGED,
    "unavailable": STATUS_DISCONNECTED,
    "faulted": STATUS_DISCONNECTED,
}

# Statuses in which a charge point transfers no energy. SuspendedEV and
# SuspendedEVSE keep the cable attached but stop the current, so the load is a
# measured zero, not missing data.
NO_FLOW_STATUS = frozenset(
    {
        "available",
        "preparing",
        "reserved",
        "suspendedev",
        "suspendedevse",
        "finishing",
        "unavailable",
        "faulted",
    }
)


def _now():
    return time.time()


def _meter_age(stamp):
    """Seconds since the proxy's last MeterValues frame, or None if unknown."""
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    try:
        when = datetime.strptime(stamp.strip(), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    return max(0.0, _now() - when.timestamp())


def _sample(meter, *names):
    """Return (value, unit) from the first measurand the proxy published."""
    for name in names:
        entry = meter.get(name)
        if not isinstance(entry, dict):
            continue
        try:
            value = float(entry.get("value"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            return value, str(entry.get("unit") or "").strip().lower()
    return None, ""


def _kwh(value, unit):
    """Convert a register reading to kWh, or None for an unknown unit."""
    if unit in ("wh", "w\u00b7h", "watthour"):
        return value / 1000.0
    if unit in ("kwh", "kw\u00b7h", "kilowatthour"):
        return value
    return None


def charger_status(raw):
    if raw in (0, 5, 6, 9, 10, 11, 13, 14):
        return 2
    if raw == 1:
        return 3
    if raw == 3:
        return 0
    if raw in (2, 8, 12, 15):
        return 1
    return None


def _status_and_power(snapshot, meter, require_meter):
    """Resolve charging evidence before updating the D-Bus projection."""
    status = snapshot.get("charger_status")
    if status is None:
        status = charger_status(snapshot.get("mercedes_charging_status"))
    if snapshot.get("at_site") is False:
        status = 0
    power = meter.get("/Ac/Power") if require_meter else snapshot.get("power")
    if require_meter and power is not None and power > 50:
        # The dedicated home circuit is stronger evidence than missing GPS.
        status = 2
    elif require_meter and snapshot.get("at_site") is None and status != 0:
        status = None
    return status, power


class Charger:
    """Project one shared vehicle snapshot and optional meter onto charger D-Bus."""

    def __init__(
        self,
        *,
        instance,
        version,
        bus_suffix,
        phases=1,
        name="EV Charger",
        connection="Mercedes / local meter",
        ocpp_endpoint="",
        meter_max_age=90.0,
    ):
        self.service = EvChargerService(
            instance,
            version,
            bus_suffix=bus_suffix,
            custom_name=name,
            product_name="dbus-ev",
            connection=connection,
            register=False,
            ocpp_endpoint=ocpp_endpoint,
        )
        self.phases = phases
        self.meter_max_age = float(meter_max_age)
        self.service.svc["/NrOfPhases"] = phases
        self._energy_kwh = None
        self.update({"ok": False})
        self.service.register()

    def update(self, snapshot, meter=None, require_meter=False):
        # Expired vehicle fields cannot establish location or charging status.
        snapshot = snapshot if snapshot.get("ok") else {}
        meter = meter or {}
        status, power = _status_and_power(snapshot, meter, require_meter)
        # The dedicated meter has its own MQTT freshness deadline. A cloud
        # outage must not hide its live measurements, including an idle 0 W.
        # An idle circuit alone cannot establish whether a vehicle is plugged in.
        source_ready = meter.get("/Connected") != 0 if require_meter else status is not None
        usable = source_ready and power is not None
        self.service.set_connected(usable)
        svc = self.service.svc
        svc["/Status"] = status if usable else 0
        svc["/Ac/Power"] = power if usable else None
        # Only a real lifetime meter can provide lifetime energy. Daily energy
        # and vehicle charge percentages are neither lifetime nor session energy.
        svc["/Ac/Energy/Forward"] = meter.get("/Ac/Energy/Forward") if usable else None
        svc["/Current"] = meter.get("/Ac/Current") if usable else None
        svc["/Ac/Frequency"] = meter.get("/Ac/Frequency") if usable else None
        for phase in (1, 2, 3):
            for field in ("Power", "Voltage", "Current", "PowerFactor"):
                path = f"/Ac/L{phase}/{field}"
                svc[path] = meter.get(path) if usable else None
        self.service.update_session(None, None)

    def update_ocpp(self, snapshot):
        """Publish charger measurements taken from the local OCPP proxy.

        Missing data clears the values: a last-known reading must not look live
        after the proxy stops answering. A lower lifetime register is treated
        as an old frame and cannot move the published energy backwards.
        """
        snapshot = snapshot or {}
        usable = bool(snapshot) and snapshot.get("chargePoint") is not False
        meter = snapshot.get("meter") if isinstance(snapshot.get("meter"), dict) else {}
        power, _ = _sample(meter, "Power.Active.Import")
        phases = [_sample(meter, f"Power.Active.Import.Phase.L{n}")[0] for n in (1, 2, 3)]
        if power is None and any(value is not None for value in phases):
            power = sum(value for value in phases if value is not None)
        l1_power = phases[0] if phases[0] is not None else power
        status_text = str(snapshot.get("status") or "").strip().lower()
        meter_age = _meter_age(snapshot.get("meterUpdatedAt"))
        stale_frame = meter_age is not None and meter_age > self.meter_max_age
        stale = status_text not in NO_FLOW_STATUS and stale_frame
        if stale:
            # The proxy keeps the last frame forever. While the status says
            # energy flows, an old frame must not look like a live reading.
            power = None
            l1_power = None
        if status_text in NO_FLOW_STATUS and (
            snapshot.get("idle") is True or stale_frame or power is None or power <= 50
        ):
            # A status that transfers no energy means no load. A measured zero
            # lets a consumer tell "no EV load now" from "no EV data", and an
            # idle snapshot also drops the last session's frame.
            power = 0.0
            l1_power = 0.0
        current, _ = _sample(meter, "Current.Import", "Current.Import.Phase.L1")
        voltage, _ = _sample(meter, "Voltage", "Voltage.Phase.L1")
        if stale_frame:
            # Current and voltage come from the same old frame, so they are
            # not live either, whatever the status says about energy flow.
            current = None
            voltage = None
        raw_energy, energy_unit = _sample(meter, "Energy.Active.Import.Register")
        energy = _kwh(raw_energy, energy_unit) if raw_energy is not None else None
        if energy is not None:
            if self._energy_kwh is not None and energy < self._energy_kwh:
                energy = self._energy_kwh
            else:
                self._energy_kwh = energy
        status = OCPP_STATUS.get(status_text)
        if usable and power is not None and power > 50:
            # A live power reading is stronger evidence than an idle status.
            status = STATUS_CHARGING
        self.service.set_connected(usable)
        svc = self.service.svc
        svc["/Status"] = status if usable else STATUS_DISCONNECTED
        svc["/Ac/Power"] = _round_valid(power, 1) if usable else None
        svc["/Ac/L1/Power"] = _round_valid(l1_power, 1) if usable else None
        svc["/Current"] = _round_valid(current, 2) if usable else None
        svc["/Ac/L1/Current"] = _round_valid(current, 2) if usable else None
        svc["/Ac/L1/Voltage"] = _round_valid(voltage, 1) if usable else None
        svc["/Ac/Energy/Forward"] = _round_valid(energy, 3) if usable else None
