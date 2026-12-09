import hashlib
import hmac
import re
from collections import defaultdict
from datetime import datetime, timezone

# Jellyseerr media status
PROCESSING, PARTIALLY_AVAILABLE, AVAILABLE = 3, 4, 5


def now():
    return datetime.now(timezone.utc)


def parse_dt(s):
    """Parse the ISO timestamps Jellyfin/*arr/Jellyseerr return (7-digit fractions, 'Z')."""
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    s = re.sub(r"(\.\d{6})\d+", r"\1", s)
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def guest_jellyfin_ids(c, cfg):
    wanted = {g["username"].lower() for g in cfg["guests"]}
    return {u["Id"]: u["Name"] for u in c.jellyfin.get("/Users") if u["Name"].lower() in wanted}


def requests_by_media(requests):
    grouped = defaultdict(list)
    for r in requests:
        grouped[r["media"]["id"]].append(r)
    return grouped


def requester_jf_id(req):
    return (req.get("requestedBy") or {}).get("jellyfinUserId")


def only_guests_requested(media_requests, guest_ids):
    """True when every request for this media came from a guest. Anything you (or any
    non-guest) also asked for is never deleted."""
    return all(requester_jf_id(r) in guest_ids for r in media_requests)


def sign(secret, request_id):
    return hmac.new(secret.encode(), str(request_id).encode(), hashlib.sha256).hexdigest()[:32]


def verify(secret, request_id, sig):
    return hmac.compare_digest(sign(secret, request_id), sig or "")


def remove_media(c, media, delete_from_arr, dry_run):
    """Delete files via Radarr/Sonarr and clear the Jellyseerr entry so it can be re-requested."""
    title = media_title(media)
    if dry_run:
        print(f"[dry-run] would delete {title}")
        return
    ext_id = media.get("externalServiceId")
    if delete_from_arr and ext_id:
        path = "/movie/" if media["mediaType"] == "movie" else "/series/"
        c.arr_for(media["mediaType"]).delete(f"{path}{ext_id}", deleteFiles="true",
                                             addImportExclusion="false", addImportListExclusion="false")
    c.seerr.delete(f"/media/{media['id']}")
    print(f"deleted {title}")


def media_title(media):
    return media.get("_title") or f"{media['mediaType']} tmdb:{media.get('tmdbId')}"


def fill_title(c, media):
    """Look up a human title once (Jellyseerr request objects don't carry it)."""
    if media.get("_title"):
        return media["_title"]
    kind = "movie" if media["mediaType"] == "movie" else "tv"
    try:
        info = c.seerr.get(f"/{kind}/{media['tmdbId']}")
        media["_title"] = info.get("title") or info.get("name")
    except Exception:
        media["_title"] = media_title(media)
    return media["_title"]
