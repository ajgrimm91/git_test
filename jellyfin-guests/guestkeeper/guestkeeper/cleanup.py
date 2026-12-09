"""Delete guest-requested content:

* 7 days after the requester finished watching it, or
* 30 days after it arrived (or was last watched) if they never finished it.

Only media requested exclusively by guests is ever touched.
"""
from dataclasses import dataclass
from datetime import timedelta

from . import common
from .common import AVAILABLE, PARTIALLY_AVAILABLE, parse_dt


@dataclass
class WatchState:
    finished: bool
    last_played: object  # datetime | None


def decide(added_at, states, now, watched_days=7, unwatched_days=30):
    """Return (delete: bool, reason: str). Pure function, unit tested."""
    finished = [s.last_played for s in states if s.finished and s.last_played]
    if finished:
        done = max(finished)
        if now - done >= timedelta(days=watched_days):
            return True, f"finished {(now - done).days}d ago"
        return False, f"finished {(now - done).days}d ago, keeping {watched_days}d"
    activity = [d for d in [added_at, *(s.last_played for s in states)] if d]
    if not activity:
        return False, "no dates known"
    last = max(activity)
    if now - last >= timedelta(days=unwatched_days):
        return True, f"not finished, untouched for {(now - last).days}d"
    return False, f"not finished, untouched for {(now - last).days}d of {unwatched_days}d"


def watch_state(c, user_id, media):
    item_id = media.get("jellyfinMediaId")
    if not item_id:
        return None
    if media["mediaType"] == "movie":
        items = c.jellyfin.get("/Items", userId=user_id, ids=item_id)["Items"]
    else:
        items = c.jellyfin.get("/Items", userId=user_id, parentId=item_id, recursive="true",
                               includeItemTypes="Episode", isMissing="false")["Items"]
    if not items:
        return None
    data = [i.get("UserData") or {} for i in items]
    played = [parse_dt(d.get("LastPlayedDate")) for d in data if d.get("LastPlayedDate")]
    return WatchState(all(d.get("Played") for d in data), max(played) if played else None)


def run(c, cfg):
    dry = cfg.get("dry_run", True)
    guest_ids = common.guest_jellyfin_ids(c, cfg)
    now = common.now()
    for media_id, reqs in common.requests_by_media(c.all_requests()).items():
        requesters = {common.requester_jf_id(r) for r in reqs}
        if not requesters & guest_ids.keys():
            continue
        media = reqs[0]["media"]
        title = common.fill_title(c, media)
        if not common.only_guests_requested(reqs, guest_ids):
            print(f"keep {title}: also requested by a non-guest")
            continue
        if media.get("status") not in (AVAILABLE, PARTIALLY_AVAILABLE):
            continue
        states = [s for s in (watch_state(c, uid, media) for uid in requesters) if s]
        added = parse_dt(media.get("mediaAddedAt")) or parse_dt(media.get("updatedAt"))
        delete, reason = decide(added, states, now,
                                cfg.get("watched_retention_days", 7),
                                cfg.get("unwatched_retention_days", 30))
        print(f"{'DELETE' if delete else 'keep'} {title}: {reason}")
        if delete:
            common.remove_media(c, media, delete_from_arr=True, dry_run=dry)
