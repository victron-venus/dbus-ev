# OCPP snapshot (read-only telemetry)

`OCPP_SNAPSHOT_URL` lets the bridge read charger telemetry **directly from the
OCPP proxy on the LAN**, without Home Assistant and without the internet. The
proxy sits next to the charge point and serves the last OCPP 1.6 frames it saw
as JSON; this bridge polls it and publishes the values on the charger service.

The purpose is local availability: Home Assistant may run off-site, and the
charger must stay visible on the GX device when that link is down. The URL is
expected to be a LAN address of the proxy, for example
`http://10.0.0.58:30901/snapshot`.

## Configuration

```python
OCPP_SNAPSHOT_URL = "http://10.0.0.58:30901/snapshot"
OCPP_SNAPSHOT_TTL = 15.0  # s; older snapshots are cleared, not shown
OCPP_SNAPSHOT_INTERVAL = 5.0  # s; one request at a time
OCPP_SNAPSHOT_TIMEOUT = 8.0  # s; a stalled LAN request is dropped
```

A failed request is retried once after one second, inside the same poll. A
dropped LAN connection therefore does not wait for the next interval. The last
values stay live while the snapshot is younger than `OCPP_SNAPSHOT_TTL`. Two
full `OCPP_SNAPSHOT_TIMEOUT` waits plus the one-second retry take longer than
the TTL, so a hard stall can still clear the values. Only when both attempts
fail does the poll count as failed, and that is logged once per outage.

`http://` and `https://` are accepted. Values are rejected with a warning and
leave the reader off when they carry credentials, a query string, a fragment,
another scheme, no host or an out-of-range port. The same length limit as
`OCPP_ENDPOINT` applies.

## What is published

| Snapshot field | D-Bus path |
|---|---|
| `meter["Power.Active.Import"]` | `/Ac/Power` (W) |
| `meter["Power.Active.Import.Phase.L1"]` (else the total) | `/Ac/L1/Power` |
| `meter["Current.Import"]` or `.Phase.L1` | `/Current`, `/Ac/L1/Current` |
| `meter["Voltage"]` or `.Phase.L1` | `/Ac/L1/Voltage` |
| `meter["Energy.Active.Import.Register"]` | `/Ac/Energy/Forward` (kWh) |
| `status` | `/Status` (Venus enum) |
| `chargePoint` | `/Connected` (1 unless `false`) |

When the snapshot has no total power, `/Ac/Power` is the sum of the phase
powers it does have. Values are rounded before they go out: `/Ac/Power` and
`/Ac/L1/Power` to 1 decimal, `/Current` to 2, `/Ac/L1/Voltage` to 1 and
`/Ac/Energy/Forward` to 3.

Energy is converted from Wh when the snapshot says Wh and is accepted already
in kWh; a missing unit or any other unit leaves the path unknown. A lower
lifetime register is treated as an old frame and cannot move the value
backwards; the guard lives in memory, so a restart starts from the register
again.

Missing measurands stay unknown. The bridge never invents a zero, and a
snapshot older than `OCPP_SNAPSHOT_TTL` clears every measurement it published,
so a last-known reading never looks live. An expired snapshot also sets
`/Connected` to 0 and `/Status` to 0 (disconnected).

One case is not missing data: when the status transfers no energy (`Available`,
`Preparing`, `Reserved`, `SuspendedEV`, `SuspendedEVSE`, `Finishing`,
`Unavailable`, `Faulted`) and the snapshot has no power reading, `/Ac/Power`
and `/Ac/L1/Power` are 0. A suspended session keeps the cable attached but
stops the current, so no load flows. The same zero applies when the snapshot is
idle, even if the meter still holds the last session's frame. A consumer such
as inverter-control can then tell "no EV load now" from "no EV data"; without
the zero it treats an idle charger as a missing meter.

A `MeterValues` frame older than `OCPP_METER_MAX_AGE` (90 s by default) is not
a live reading: `/Current` and `/Ac/L1/Voltage` become unknown for any status.
While the status is not in the no-energy list above, `/Ac/Power` and
`/Ac/L1/Power` also become unknown. The lifetime `/Ac/Energy/Forward` register
stays. The proxy keeps the last frame forever, so a charge point that stops
sending frames would otherwise look live. A snapshot without `meterUpdatedAt`
keeps its readings, because the age cannot be proven. A no-energy status still
publishes 0 W for the power paths as described above.

An empty `meter` in the proxy snapshot means the charge point sends no
`MeterValues` frames, which is normal when no session runs. The proxy keeps the
last readings in memory only, so a proxy restart clears them. In both cases
`/Ac/Power` and `/Ac/Energy/Forward` stay unknown until the next `MeterValues`.

Status mapping: `Available`, `Preparing`, `Reserved`, `SuspendedEV` and
`SuspendedEVSE` mean a connected vehicle (1); `Charging` is 2; `Finishing` is
3 (charged); `Unavailable` and `Faulted` are 0. Any other status leaves
`/Status` unknown. A live power reading above 50 W wins over any status.

## One owner

The integrated charger projection (`CHARGER_ENABLED`, Mercedes/evcc) publishes
the same measurement paths. Exactly one writer is allowed, so the service
refuses to start when both `OCPP_SNAPSHOT_URL` and `CHARGER_ENABLED` are set.
The vehicle service keeps running from its usual source either way.

## Read-only

The proxy is only read. The bridge sends no OCPP frame, opens no CSMS session
and writes nothing back, so there is no command path. `/SetCurrent` and the
other compatibility paths remain read-only.

## Checking it

```sh
ssh root@cerbo 'tail -n 40 /var/log/dbus-ev/current'
ssh root@cerbo 'dbus -y com.victronenergy.evcharger.charger /Ac/Power GetValue'
ssh root@cerbo 'dbus -y com.victronenergy.evcharger.charger /Ac/Energy/Forward GetValue'
```

The log shows `OCPP snapshot unavailable: ...` when the proxy stops answering
for a whole poll, including the one-second retry, and `OCPP snapshot recovered`
when it returns. Repeated failures do not repeat the warning, and a single
retried request stays silent.
