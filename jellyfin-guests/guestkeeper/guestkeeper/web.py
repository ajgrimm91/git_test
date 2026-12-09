"""Tiny web page behind the 'cancel this request' link in the slow-download email."""
import html
import re
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

from . import common, eta_watch
from .common import AVAILABLE, PARTIALLY_AVAILABLE

PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>body{{font:17px/1.5 system-ui,sans-serif;max-width:32rem;margin:3rem auto;padding:0 1rem;color:#222}}
button{{font:inherit;padding:.6rem 1.2rem;border-radius:.4rem;border:0;background:#b3261e;color:#fff}}</style>
<h1>{title}</h1>{body}"""


def abandon(c, cfg, req, guest_ids):
    media = req["media"]
    media_reqs = [r for r in c.all_requests() if r["media"]["id"] == media["id"]]
    if not common.only_guests_requested(media_reqs, guest_ids):
        # someone else wants it too: just withdraw this guest's request
        if not cfg.get("dry_run", True):
            c.seerr.delete(f"/request/{req['id']}")
        return
    arr = c.arr_for(media["mediaType"])
    key = "movieId" if media["mediaType"] == "movie" else "seriesId"
    if not cfg.get("dry_run", True):
        for rec in arr.get("/queue", pageSize=1000)["records"]:
            if rec.get(key) == media.get("externalServiceId"):
                arr.delete(f"/queue/{rec['id']}", removeFromClient="true", blocklist="false")
    common.remove_media(c, media, delete_from_arr=True, dry_run=cfg.get("dry_run", True))


def make_app(c, cfg):
    def app(environ, start):
        def reply(status, title, body):
            start(status, [("Content-Type", "text/html; charset=utf-8")])
            return [PAGE.format(title=html.escape(title), body=body).encode()]

        m = re.fullmatch(r"/r/(\d+)", environ.get("PATH_INFO", ""))
        sig = parse_qs(environ.get("QUERY_STRING", "")).get("sig", [""])[0]
        if not m or not common.verify(cfg["secret"], m.group(1), sig):
            return reply("404 Not Found", "Link not valid", "<p>This link is invalid or expired.</p>")
        req_id = int(m.group(1))
        try:
            req = c.seerr.get(f"/request/{req_id}")
        except Exception:
            return reply("200 OK", "Already cancelled", "<p>This request no longer exists.</p>")
        guest_ids = common.guest_jellyfin_ids(c, cfg)
        if common.requester_jf_id(req) not in guest_ids:
            return reply("403 Forbidden", "Not allowed", "<p>This request can't be cancelled here.</p>")
        title = common.fill_title(c, req["media"])
        if req["media"].get("status") in (AVAILABLE, PARTIALLY_AVAILABLE):
            return reply("200 OK", title, "<p>Good news: it's already downloaded and in Jellyfin.</p>")

        if environ["REQUEST_METHOD"] == "POST":
            abandon(c, cfg, req, guest_ids)
            return reply("200 OK", title, "<p>Cancelled. You can request it again any time.</p>")

        recs = eta_watch.queue_index(c).get((req["media"]["mediaType"], req["media"].get("externalServiceId")))
        eta = eta_watch.eta_for(recs or [])
        when = f"about {eta_watch.human(eta - common.now())}" if eta else "unknown"
        body = (f"<p>Time left: <b>{html.escape(when)}</b></p>"
                f"<p>Do nothing to keep waiting, or cancel the request:</p>"
                f'<form method=post action="/r/{req_id}?sig={html.escape(sig)}">'
                f"<button>Cancel this request</button></form>")
        return reply("200 OK", title, body)

    return app


def serve(c, cfg, port=8080):
    print(f"web: listening on :{port}")
    make_server("0.0.0.0", port, make_app(c, cfg)).serve_forever()
