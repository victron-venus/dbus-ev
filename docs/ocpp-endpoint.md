# OCPP endpoint (read-only)

`OCPP_ENDPOINT` records **where the charge point's OCPP 1.6 CSMS traffic
goes** — typically an OCPP proxy in front of the vendor cloud — so the value is
visible next to the charger on the GX device instead of only in a notebook.

The bridge is telemetry-only: it never opens this WebSocket, never authorizes a
session and owns no command path. It publishes the string and nothing else.

## Configuration

Set it in `/data/dbus-ev/local_config.py`:

```python
# Directly at the CSMS, or at a proxy that fans traffic out to the CSMS
# and Home Assistant.
OCPP_ENDPOINT = "ws://192.0.2.10:9000/AUTEL-MAXI"
```

`ws://` and `wss://` are accepted, with a host, an optional port and an
optional path. The value is published as the read-only D-Bus path
`/OcppEndpoint` on the charger service (`com.victronenergy.evcharger.<suffix>`)
and is therefore visible in `dbus -y` / GUI v2 diagnostics.

Unsafe or unusable values are rejected with a warning in the service log and
the path stays unpublished:

- any scheme other than `ws`/`wss` (for example `http://`);
- a missing host, an unparseable URL, or a port outside 1–65535;
- embedded credentials (`ws://user:secret@host/...`);
- a query string or fragment (`...?token=...`), which is where tokens tend to
  be pasted;
- more than 256 characters.

Nothing is rewritten: a rejected value is not silently trimmed into something
that would look accepted.

## Deployment notes

- The endpoint is informational. Changing it does not reconfigure the charger;
  the charger's own CSMS URL setting (vendor app, local web UI, or DHCP/DNS
  redirection) remains the single source of truth for where it connects.
- Because `/OcppEndpoint` is outside the evcharger contract, VRM and the GUI
  ignore it. It is added only when the operator configures a value, so a fresh
  installation exposes exactly the documented paths.
- Keep credentials out of the URL. An OCPP proxy that needs an `Authorization`
  header terminates the charger's WebSocket itself; the token belongs to that
  proxy's private configuration, never to `local_config.py` copied between
  devices.
- After editing the file, restart the service and confirm the export:

```sh
ssh root@cerbo 'svc -t /service/dbus-ev'
ssh root@cerbo 'dbus -y com.victronenergy.evcharger.charger /OcppEndpoint GetValue'
```

If the path is missing, check `/var/log/dbus-ev/current` for the
`OCPP_ENDPOINT ignored: ...` warning that names the rejected reason.
