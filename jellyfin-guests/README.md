# Guest cleanup

Removes movies and shows that only guests requested in Seerr:

- 7 days after a guest who requested it finished it, or
- 30 days after it arrived or was last watched, if nobody finished it.

It is one PHP file that runs once a day on orthanc (Unraid) as the User Script `guest_cleanup`, then exits. There is no container, and it installs nothing. With no guest titles to check, a run is about seven small web requests on orthanc itself. It checks that Seerr, Radarr, Sonarr and Jellyfin all answer, and sends an Unraid notification if one doesn't.

A guest is any Seerr user who isn't an admin. To treat a non-admin account as household, add its name to `KEEP_USERS`.

A title is always kept if anyone who isn't a guest also requested it, if it was in Radarr or Sonarr before the guest asked, if anyone was partway through it in the last 30 days (for the 7-day rule), or if any lookup fails.

`LIVE` at the top of the script is `false` until AJ turns deletion on. While it is `false`, the log says what would be deleted. When live, it removes at most 10 titles per run, sends an Unraid notification for each, and records them in `removed.log` beside the script.

API keys are read from Seerr's `settings.json` at run time. Don't add any to this repo.

Test with `tests/run.sh`.
