# Changelog

## [0.2.21] - Unreleased

### Changed

- chore(deps): refresh pip-compile outputs application dependencies (#280)
- chore(deps): update github actions and reusable workflows (#278)
- ci: render the toolkit pin at e8b0536b (#279)
- ci: render the toolkit pin at cb4d137b (#277)
- ci: render the toolkit pin at f54b96a9 (#276)
- ci: render the toolkit pin at 16fa162d (#275)
- ci: render the toolkit pin at 938ad185 (#274)
- chore(deps): update application dependencies (#265)
- ci: render the toolkit pin at fb307909 (#273)
- fix(vehicle-engine): move golang.org/x/net to 0.64.0 (#272)
- ci: render the toolkit pin at ef16a77c (#271)
- ci: render the toolkit pin at 9a977edb (#270)
- ci: render the toolkit pin at 519b64d2 (#269)
- ci: render the toolkit pin at 4f9519d2 (#268)
- ci: render the toolkit pin at 193c1c98 (#267)
- ci: render the toolkit pin at 5dbab6f5 (#266)
- ci: render the toolkit pin at 83e3e723 (#263)
- ci: render the toolkit pin at 6340be59 (#262)
- ci: delete the workflow files at .github that never run (#261)
- ci: render at toolkit 89b4bf4a (#260)
- chore(deps): update github actions and reusable workflows (#258)
- ci: render at toolkit 8b4c4f83 (#257)
- chore(deps): update github actions and reusable workflows (#255)
- ci: call the ladder at the revision the rest of the tree runs (#256)
- chore(deps): update github actions and reusable workflows (#254)
- ci: render at toolkit 4ca9fd7b (six-tier runner ladder) (#253)
- ci: re-vendor onto the 955981c5 toolkit and its bundles (#252)
- ci: re-vendor onto the f4e4630b toolkit and its bundles (#251)
- ci: pin the runner ladder to dcfc971a (#250)
- ci: re-render the release engine at the merged toolkit revision (#249)
- ci: pin the runner ladder to 70e50681 (#248)
- chore(deps): update application dependencies (#247)
- ci: pin the runner ladder to the merged toolkit revision (#246)
- ci: unify the toolkit pin on one revision (#245)
- chore(deps): update github actions and reusable workflows (#244)
- ci: pin the runner ladder at 2ebd427 (#243)
- ci: run the suite through the shared runner ladder (#242)
- chore(deps): update github actions and reusable workflows (#241)
- chore(ci): move the toolkit pin to 4978df4 (#240)
- chore(ci): render the release tooling from the current toolkit revision (#239)
- Update Application dependencies (#230)
- ci: move the vendored toolkit files to the current revision (#238)
- ci: align the remaining toolkit callers with the recorded revision (#237)
- ci: declare the single-entry release queue and re-render the toolkit (#236)
- chore(ci): retarget local workflow toolkit pins to current revision (#235)
- ci: declare the single-entry release queue and re-render the toolkit (#234)
- ci: declare the single-entry release queue and re-render the toolkit (#233)
- fix(ci): align reusable-workflow permissions; remove invalid concurrency queue key (#232)
- chore(ci): sync the generated workflows to the current toolkit (#231)
- chore(ci): pin the v0.1.18 toolkit revision and re-render (#229)
- chore(ci): pin the v0.1.17 toolkit revision and re-render (#228)
- chore: bump Go toolchain to 1.27.5 (#227)
- chore(ci): pin the released toolkit revision and add the vendored drift check (#226)
- fix(ci): let the release gate use the shared runner ladder (#225)
- Update GitHub Actions and reusable workflows (#224)
- fix(release): publish stable without an environment reviewer rule (#223)

### Upgrade

TODO(release-owner)

### Security

TODO(release-owner)

## [0.2.20] - 2026-12-09

### Fixed

- Clear current and voltage when the last `MeterValues` frame is older than `OCPP_METER_MAX_AGE`, whatever the charge point status is. A status without energy published 0 W, but the old frame still kept `/Current` and `/Ac/L1/Voltage` alive.

### Upgrade

Use the existing update procedure and preserve local configuration. No new setting is required.

### Security

- The change only decides when a reading is too old to publish. The snapshot reader stays read-only, keeps the same URL checks, and adds no command path and no network destination.

## [0.2.19] - 2026-12-09

### Fixed

- Stop an old `MeterValues` frame from looking live while the charge point still reports that energy flows. The proxy keeps its last frame forever, so a charge point that stopped sending frames published stale power. A frame older than `OCPP_METER_MAX_AGE` (90 s by default) now leaves power, current and voltage unknown; the lifetime energy register stays. A snapshot without `meterUpdatedAt` keeps its readings.

### Upgrade

Use the existing update procedure and preserve local configuration. No new setting is required; `OCPP_METER_MAX_AGE` has a safe default.

### Security

- The change only decides when a reading is too old to publish. The snapshot reader stays read-only, keeps the same URL checks, and adds no command path and no network destination.

## [0.2.18] - 2026-12-09

### Fixed

- Publish a measured 0 W on the charger when the OCPP status transfers no energy and the snapshot has no power reading, including `SuspendedEV` and `SuspendedEVSE`, and when the snapshot is idle. A consumer such as inverter-control can then tell "no EV load now" from "no EV data", and the last session's power no longer looks live after a stop.

### Upgrade

Use the existing update procedure and preserve local configuration. No new setting is required and no configuration migration is required.

### Security

- The change only affects the value published for an idle or suspended charge point. The snapshot reader stays read-only, keeps the same URL checks, and adds no command path and no network destination.

## [0.2.17] - 2026-12-09

### Added

- Read charger telemetry directly from the OCPP proxy over HTTP on the LAN with `OCPP_SNAPSHOT_URL`, so the GX device keeps charger power, current, voltage, energy and status when Home Assistant or the internet is down. See [docs/ocpp-snapshot.md](docs/ocpp-snapshot.md).

### Fixed

- Make the LAN read of the OCPP proxy tolerant of one stalled request: a failed poll is retried once after one second before it counts as an outage, and the socket timeout is configurable with `OCPP_SNAPSHOT_TIMEOUT` (8 s by default). The charger values stay published while the retry succeeds, and the warning still appears once per real outage.

### Upgrade

Use the existing update procedure and preserve local configuration. Provision the pinned TLS dependencies with `install-tls-deps.sh` before updating. Set `OCPP_SNAPSHOT_URL` to the proxy's `/snapshot` URL on the LAN and keep `CHARGER_ENABLED = False`, because one service cannot publish charger measurements from two sources. No new setting is required; `OCPP_SNAPSHOT_TIMEOUT` has a safe default. No other configuration migration is required.

### Security

- The snapshot reader is read-only. It accepts only `http://` and `https://` URLs without credentials, query strings or fragments, and it never connects to the OCPP endpoint.

The retry changes only the local read of the proxy. The snapshot reader stays read-only, keeps the same URL checks (`http://` and `https://` only, no credentials, query string or fragment), and still sends no OCPP frame and opens no CSMS session. A longer timeout and one extra request add no command path and no new network destination. Certificate and hostname verification stay enabled for `https://` URLs.

## [0.2.15] - Unreleased

### Added

- Read charger telemetry from the OCPP proxy over HTTP on the LAN with `OCPP_SNAPSHOT_URL`, so the GX device keeps charger power, current, voltage, energy and status when Home Assistant or the internet is down. Values expire after `OCPP_SNAPSHOT_TTL` (15 s) and are cleared rather than shown as live; the lifetime register cannot move backwards. The reader is read-only and mutually exclusive with `CHARGER_ENABLED`. See [docs/ocpp-snapshot.md](docs/ocpp-snapshot.md).
- Report an operator-configured OCPP 1.6 endpoint as the read-only `/OcppEndpoint` path on the charger service. Accept only `ws://` and `wss://` URLs with a host and optional path; credentials, query strings, fragments, other schemes and out-of-range ports are rejected with a warning and leave the path unpublished. The bridge never connects to the endpoint and gains no command path. See [docs/ocpp-endpoint.md](docs/ocpp-endpoint.md).

### Changed

- Follow the VW Group EU Data Act portal move (#186).
- Keep the evcc source upgrade coupled to its patch (#185).
- keep local instruction files out of git.
- add a navigation index for docs/.
- Prevent BlueLink account cache aliases in the evcc update (#182).
- Keep experimental engine replacements aligned with upstream (#181).
- verify the current default branch before reviewed merges.
- preserve automerge withdrawal after base advances (#169).
- reevaluate reviewed dependency merges after CI (#168).
- cover ordinary documentation without weakening validation (#166).

### Upgrade

Use the existing update procedure and preserve local configuration. No configuration migration is required. Offline engine tests and package checks do not establish live vehicle, account or hardware acceptance.

### Security

- Update the optional vehicle engine to `golang.org/x/net` 0.62.0 and its required compatible Go module dependencies, fixing the HTML parser and renderer issues GO-2026-6860 and GO-2026-6866 in its provider dependency graph.
- Retain the exact reviewed provider source and conservative patches, TLS verification, and hash-verified optional runtime assets.

## [0.2.14] - 2026-11-02
### Security

- Update the optional vehicle engine to `golang.org/x/net` 0.62.0 and its required compatible Go module dependencies, fixing the HTML parser and renderer issues GO-2026-6860 and GO-2026-6866 in its provider dependency graph.
- Retain the exact reviewed provider source and conservative patches, TLS verification, and hash-verified optional runtime assets.

### Upgrade

Use the existing update procedure and preserve local configuration. No configuration migration is required. Offline engine tests and package checks do not establish live vehicle, account or hardware acceptance.

## [0.2.13] - 2026-10-27

### Changed

- Ship the rebuilt, hash-verified CPython 3.12 ARMv7 CFFI wheel used by the optional TLS runtime.
- Refresh the pinned wheel build backend to setuptools 84.1.0 while preserving the reviewed wheel-only runtime closure.

### Upgrade

Install the new package through the existing update procedure, preserving local configuration and the previous immutable package for rollback. Use the supplied, hash-verified wheel set for the optional TLS runtime; do not mix it with an older dependency closure. No configuration migration is required.

### Security

Keep certificate and hostname verification enabled and retain the wheel integrity checks. The ARMv7 wheel rebuild changes packaging, not the transport trust policy; it does not establish live vehicle, provider-account or device acceptance.

## [0.2.12] - 2026-10-20

### Changed

- Update certifi to 2026.10.19 and the optional vehicle engine SDK to Go 1.27.3.
- Allow the release API status to catch up for up to five minutes while preserving exact run identity, attempt and required-check validation.
- Update the locked aiohttp client to 3.14.4. Install local validation dependencies from the same uv lock used by CI and retain the hashed Bandit tool environment.

### Upgrade

Use the existing update procedure, preserve local configuration and retain the previous immutable package for rollback. No configuration migration is required.

### Security

The certificate bundle removes the distrusted emSign ECC Root CA - G3 (GHSA-6q48-6c7w-9gw2). Go 1.27.3 fixes GO-2026-6809 in the optional vehicle engine certificate-verification path. Certificate and hostname verification remain enabled. Offline checks do not establish live vehicle, provider-account or device acceptance.

## [0.2.11] - 2026-10-18

### Changed

- Route Dependabot metadata approval through the trusted default branch while preserving the existing author and review policy.
- Refresh pinned shared CI workflows and their source-bound release validation.

### Upgrade

Use the documented upgrade procedure and preserve local configuration and data. No configuration migration is required. Keep the previous immutable release available for rollback.

### Security

This maintenance release preserves the existing security and release-validation requirements. Publication does not deploy the service or establish physical-device acceptance.

## [0.2.10] - 2026-10-17

### Changed

- Link the maintained source-bound RC fuzzing process and verified results.

### Upgrade

Use the existing installation procedure and preserve local configuration. This documentation maintenance release leaves runtime behavior and configuration unchanged.

### Security

No new runtime vulnerability fix or target-device acceptance is claimed. Existing release, integration and device validation remain required.

## [0.2.9] - Development line

### Changes

- Retain generated Go fuzz corpus when the optional vehicle engine is launched
  through its reviewed Python build adapter, using the selected Go toolchain.
- Require valid committed seed corpora and preserve bounded, source-bound
  release-candidate evidence with the shared runner.
- Install the real Jinja2 parser in the development environment and require
  the Home Assistant template regression test to run instead of silently skipping it.

### Upgrade

- Use the documented update procedure and retain existing configuration and
  provider credentials. This patch introduces no configuration migration or
  changes to the read-only charger telemetry interface.
- Beta and RC packages are prereleases. Automated offline qualification does
  not establish live vehicle, provider-account or Venus OS hardware acceptance.

### Security

- Strengthen release validation and diagnostics without changing runtime TLS,
  authentication, provider opt-in or freshness policies. No new project security
  advisory is introduced by this build-system change.

## [0.2.8] - Development line

### Fixed

- Add bounded native Go fuzz qualification for public release candidates, with
  source-bound evidence, synthetic seeds and documented reproduction. PRs, betas
  and nightlies retain ordinary tests without mutation campaigns.

- Expose the charger projection as read-only telemetry and retain the existing freshness boundaries.
- Update the optional vehicle engine's HTTP/2 dependencies and simplify Mercedes decoding, connection failures and HTTP client handling.
- Interpret GitHub response status from the authoritative HTTP headers during release publication.

### Upgrade

Existing configuration and authentication data are retained. The optional engine now requires explicit `allowLegacyCrypto: true` for eight legacy provider templates; review [the compatibility policy](docs/provider-cryptography.md) and rebuild the engine before enabling them. New provider integrations remain experimental; automated tests do not establish live vehicle acceptance. Beta and RC artifacts will be built under the new base version without reusing the existing 0.2.7 release tag.

### Security

- Require TLS 1.2 or newer, forward-secret AEAD TLS 1.2 suites and strong verified certificate keys throughout the optional engine, including BMW MQTT and Fiat Cognito.
- Use cryptographic randomness for provider OAuth state/nonces and reject Bluelink CCI RSA encryption keys shorter than 2048 bits.
- Disable known weak manufacturer crypto/authentication mechanisms by default, with a named per-configuration opt-in for compatibility. No live provider/account acceptance is implied.

Keep provider tokens and credentials in the existing protected local configuration and exclude them from exported telemetry and logs. The charger projection remains read-only, and existing freshness checks continue to reject stale readings.

## [0.2.7] - Development line

### Changed

- Reduce Mercedes memory use by loading the HA HTTP client only when needed,
  removing the redundant polling thread and avoiding repeated raw telemetry copies.
- Release processed WebSocket frames while idle and decode only the configured VIN.
- Limit local MQTT subscriptions and cached fields to the 17 charger measurements.
  Suppress whole-GX keepalive republication and refresh exact meter paths for
  compatibility with older FlashMQ versions.

### Fixed

- Retry rejected MQTT keepalive and meter requests on the next tick instead of
  delaying retries until the next refresh interval.

### Compatibility

- Preserve configuration, authorization data, source timestamps and the one-second
  Mercedes freshness checks. HA and experimental provider network polls remain
  on their worker thread. No configuration or data migration is required.

### Maintenance

- Record test and build dependencies in `uv.lock` for reproducible Python checks, preserving the existing locked runtime versions.
- Publish reviewed release notes from the exact source commit used to build each candidate, preserving build provenance.
- Document contribution checks, confidential security reporting and the project-specific trust boundaries.

### Upgrade

These maintenance changes do not introduce a configuration or data migration. Retain local configuration and credentials when using the documented update procedure. Validate the candidate on an isolated system before production use; automated checks do not establish hardware acceptance.

### Security

Private vulnerability reporting and response policy are documented in SECURITY.md. This maintenance update strengthens release evidence and review instructions; it does not replace deployment authentication, network isolation or independent equipment safeguards. No new project CVE is announced by these changes.

## Unreleased

- Add an opt-in multi-brand provider engine using pinned evcc vehicle libraries (35 templates / 33 brands), with common D-Bus vehicle/charger projection. New providers are experimental and have no live vehicle validation.
- Add persistent pacing, HTTP retry budgets and conservative upstream patches; expose no vehicle-control commands.
- Allow source selection through local configuration and SetupHelper. Optional MQTT publication for new brands sends raw state only, without HA discovery or automatic sensors.
- Keep the existing Mercedes client, HA payload and default installation behavior.

All notable changes to this project will be documented in this file.

## 0.1.2

- Preserve request-start monotonic freshness so delayed replies cannot renew expired telemetry.

- Keep D-Bus and heartbeat callbacks responsive while one bounded HA worker polls.
- Include unit metadata in the existing template request, preserving power and distance conversions without extra HTTP reads.
- Reject non-finite measurements, invalidate missing power, and map unknown charging states to the unavailable enum.
- Preserve the existing monotonic stale-data timeout, device configuration, and read-only EV behavior.
- Cover blocked requests, recovery, shutdown ordering, numerical validity, and installer tests from arbitrarily named worktrees.

## [Unreleased]

### Changed
- Default POLL_INTERVAL unified to 15.0s (was 2.0 in package, 5.0 in example)

### Added
- `TANK_CAPACITY_LITERS` config → `/Capacity` on the tank service; GUIv2 now
  renders the gauge in liters.
- Remaining liters computed locally from the raw water-column sensor
  (`TANK_WATER_CM_ENTITY`) using configured tank geometry (`TANK_OFFSET_CM`,
  `TANK_RADIUS_CM`) — no HA-side template sensor; falls back to
  `Capacity × Level` when the raw sensor is unavailable.

## [Unreleased]

### Documentation
- README: full water data-flow diagram (HA sensors → dbus-pump → D-Bus → Cerbo
  MQTT topics → consumers) and valve hysteresis sequence diagram; consumer table.

## [0.1.0] - 2026-08-23

### Added
- HA-backed water tank/pump/valve D-Bus bridge for Venus OS.
- Three services: `com.victronenergy.tank.ha_tank<N>`, two `pump.startstop`
  instances (pump + city-water valve) with writable `/Mode`.
- Hysteresis valve automation (open ≤ START, close ≥ STOP), stale-sensor
  fail-safe (force CLOSED), manual `/Mode` override, anti-chatter interval,
  valve force-closed on SIGTERM/SIGINT.
- HA REST client with circuit breaker (5 failures → 60 s open), last-known
  values while unreachable, once/min error throttle.
- deploy.sh / update.sh / restart.sh trio; daemontools unit with multilog.
- CI via venus-os-ci-toolkit python workflow + secrets-template validation.

### Verified on device (Cerbo GX, Venus v3.75)
- All three services register; tank level live on MQTT
  (`N/<portal>/tank/21/Level`).
- Failure drill: HA unreachable → circuit breaker opens, `/Status` fault,
  `/Connected` 0; auto-recovery after restore.
- Keep-alive dump from laptop broker works (9255 msgs).

### Known limitations
- Round-trip control drill pending `switch.shutoff_valve` hardware back
  online (entity currently unavailable in HA; automation correctly refuses
  to command an unknown state).
