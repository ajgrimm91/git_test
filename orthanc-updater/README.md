# orthanc-updater

Safe, staged updates for the Docker apps and Jellyfin plugins on orthanc (Unraid),
with Hermes (on ecthelion) as a read-only watcher that reports to AJ over self-hosted ntfy.

## How it works

- `orthanc-updater run` (nightly User Script, 4 AM) checks every app in `apps.conf`.
- A new image must be `SOAK_DAYS` (3) old before it is applied, unless AJ approved it.
- Tiers: `auto`, `patch` (minor/major needs approval), `ask` (always needs approval), `report` (never touched).
- Each update: stop, back up appdata (tar) + image ID, update through Unraid's `update_container`,
  health check (container state, restart count, health URL) for 5 minutes.
- On failure: restore the appdata and the old image, rebuild, mark the app **held**, stop the run, alert.
- Jellyfin goes last, never while someone is streaming. Plugin updates go through the same backup/rollback.
- `MODE=dry-run` (default) changes nothing and reports what it would do.

## Hermes access

Hermes gets one SSH key on orthanc with a forced command (`hermes-gate`): it can only run
`status`, `report`, `approve <app>`, `release <app>`. No shell, no forwarding.

## Install (orthanc)

```
mkdir -p /boot/config/plugins/orthanc-updater
cp orthanc-updater hermes-gate install/apps.conf /boot/config/plugins/orthanc-updater/
cp install/updater.conf.example /boot/config/plugins/orthanc-updater/updater.conf   # fill in, chmod 600
# User Scripts: new script "orthanc-updater" with install/user-script.sh, schedule custom "0 4 * * *"
```

## Tests

`bash tests/run-tests.sh` (fake docker; no Unraid needed).
