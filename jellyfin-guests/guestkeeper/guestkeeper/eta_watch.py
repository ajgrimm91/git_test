"""Watch Radarr/Sonarr queues. When a guest's request will take longer than the
threshold, tell them the ETA and give them a link to abandon it."""
import json
import os
from datetime import timedelta

from . import common, notify
from .common import PROCESSING, parse_dt

STATE = os.environ.get("GUESTKEEPER_STATE", "/data/notified.json")


def _load():
    try:
        with open(STATE) as f:
            return set(json.load(f))
    except (FileNotFoundError, ValueError):
        return set()


def _save(ids):
    os.makedirs(os.path.dirname(STATE) or ".", exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(sorted(ids), f)


def queue_index(c):
    """{('movie', radarrId) | ('tv', sonarrSeriesId): [queue records]}"""
    idx = {}
    for kind, arr, key in (("movie", c.radarr, "movieId"), ("tv", c.sonarr, "seriesId")):
        for rec in arr.get("/queue", pageSize=1000)["records"]:
            if rec.get(key) is not None:
                idx.setdefault((kind, rec[key]), []).append(rec)
    return idx


def eta_for(records):
    """Latest estimated completion among the records, or None if unknown."""
    etas = [parse_dt(r.get("estimatedCompletionTime")) for r in records]
    etas = [e for e in etas if e]
    return max(etas) if etas else None


def human(td):
    mins = int(td.total_seconds() // 60)
    if mins < 60:
        return f"{mins} minutes"
    hours, mins = divmod(mins, 60)
    if hours < 48:
        return f"{hours}h {mins}m"
    return f"{hours // 24} days {hours % 24}h"


def abandon_url(cfg, request_id):
    return f"{cfg['public_url'].rstrip('/')}/r/{request_id}?sig={common.sign(cfg['secret'], request_id)}"


def run(c, cfg):
    threshold = timedelta(minutes=cfg.get("slow_download_minutes", 60))
    guests = {g["username"].lower(): g for g in cfg["guests"]}
    guest_ids = common.guest_jellyfin_ids(c, cfg)
    notified = _load()
    queue = None
    now = common.now()

    for req in c.all_requests():
        jf_id = common.requester_jf_id(req)
        media = req["media"]
        if jf_id not in guest_ids or req["id"] in notified or media.get("status") != PROCESSING:
            continue
        if not media.get("externalServiceId"):
            continue
        if queue is None:
            queue = queue_index(c)
        records = queue.get((media["mediaType"], media["externalServiceId"]))
        if not records:
            continue  # still searching for a release; check again next minute
        eta = eta_for(records)
        age = now - (parse_dt(req.get("createdAt")) or now)
        if eta and eta - now > threshold:
            when = f"about {human(eta - now)}"
        elif not eta and age > threshold:
            when = "an unknown amount of time (the download is stalled or waiting)"
        else:
            continue

        title = common.fill_title(c, media)
        guest = guests[guest_ids[jf_id].lower()]
        url = abandon_url(cfg, req["id"])
        body = (f"Hi {guest.get('display_name', guest['username'])},\n\n"
                f"\"{title}\" is downloading but will take {when}.\n\n"
                f"If you don't want to wait, you can cancel the request here:\n{url}\n\n"
                f"Otherwise do nothing; it will appear in Jellyfin when it's ready.\n")
        notify.email(cfg, guest.get("email"), f"\"{title}\" will take {when}", body)
        notify.jellyfin_popup(c, jf_id, f"{title} is downloading",
                              f"Ready in {when}. Check your email to cancel.")
        print(f"notified {guest['username']}: {title} ({when})")
        notified.add(req["id"])

    _save(notified)
