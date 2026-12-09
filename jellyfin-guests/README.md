# Jellyfin guest accounts

Remote guest accounts for **parents**, **kels-parents**, **shay** and **megan**.

| Requirement | How it's done |
|---|---|
| Guests can request content | **Jellyseerr**. Guests sign in with their Jellyfin login. Their requests are auto-approved (set `jellyseerr_permissions: 32` if you want to approve each one yourself). |
| Libraries rescan every 2 min | `guestkeeper setup` sets Jellyfin's *Scan Media Library* task to a 2-minute interval. |
| Guests see only Movies and TV | Each guest's Jellyfin policy allows only the libraries in `allowed_libraries`. They have no admin rights, can't delete or download content, have no Live TV, and are hidden from the login screen. |
| Remove content 7 days after watching | Hourly sweep. The 7 days start when any guest who requested the item has finished it (for a show, every episode on disk). |
| Remove unwatched content after 30 days | The same sweep. The 30 days start when the item arrived or was last played, whichever is later, so a show someone is partway through isn't deleted. |
| Tell guests about slow downloads and let them cancel | Every minute guestkeeper checks the Radarr/Sonarr queue. If a guest's request will take longer than `slow_download_minutes` (default 60), they get an email with the time left and a **Cancel this request** link. A pop-up also appears if they have Jellyfin open. It's sent once per request. |

**Safety rule:** content is only deleted if *only guests* requested it. Anything you requested, or added outside Jellyseerr, is never touched.

## Setup

Assumes Jellyfin, Radarr and Sonarr are already running.

1. **Configure.** Run `cp config.example.yaml config.yaml` and fill in the URLs, API keys, SMTP details and each guest's email. Check that `allowed_libraries` matches your library names exactly.
2. **Start Jellyseerr.** Run `docker compose up -d jellyseerr`. Open `:5055`, sign in with your Jellyfin admin account, and connect Radarr and Sonarr. Copy the API key from Settings → General into `config.yaml`.
3. **Create the users.** Run `docker compose run --rm guestkeeper setup`. It prints a password for each new account, and the passwords aren't stored anywhere. You can run it again safely to re-apply permissions.
4. **Start guestkeeper.** Run `docker compose up -d guestkeeper`. It starts in **dry-run** mode. Watch `docker compose logs -f guestkeeper` for a day. It prints `DELETE …`/`keep …` for each guest item along with the reason. When you're happy with the decisions, set `dry_run: false` and restart.
5. **Remote access.** Expose these through your reverse proxy (Caddy, Nginx Proxy Manager, Cloudflare Tunnel and so on) with HTTPS:
   - Jellyfin (`:8096`) is for watching.
   - Jellyseerr (`:5055`) is for requests.
   - guestkeeper (`:8080`) is for the cancel link. Set `public_url` to its address.

   In Jellyfin, under Dashboard → Networking, make sure remote connections are allowed.

Send each guest three things: the Jellyfin address, the Jellyseerr address, and their username and password.

## Commands

```
docker compose run --rm guestkeeper setup     # create/update users, scan interval
docker compose run --rm guestkeeper cleanup   # one retention sweep now
docker compose run --rm guestkeeper eta       # one slow-download check now
```

Tests: `cd guestkeeper && python -m pytest`
