"""Thin HTTP clients for Jellyfin, Jellyseerr, Radarr and Sonarr."""
import requests


class Api:
    def __init__(self, base_url, headers, timeout=30):
        self.base = base_url.rstrip("/")
        self.s = requests.Session()
        self.s.headers.update(headers)
        self.timeout = timeout

    def _req(self, method, path, **kw):
        r = self.s.request(method, self.base + path, timeout=self.timeout, **kw)
        r.raise_for_status()
        if r.status_code == 204 or not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            return r.text

    def get(self, path, **params):
        return self._req("GET", path, params=params or None)

    def post(self, path, json=None, **params):
        return self._req("POST", path, json=json, params=params or None)

    def put(self, path, json=None):
        return self._req("PUT", path, json=json)

    def delete(self, path, **params):
        return self._req("DELETE", path, params=params or None)


class Clients:
    def __init__(self, cfg):
        self.jellyfin = Api(cfg["jellyfin"]["url"], {"X-Emby-Token": cfg["jellyfin"]["api_key"]})
        self.seerr = Api(cfg["jellyseerr"]["url"] + "/api/v1", {"X-Api-Key": cfg["jellyseerr"]["api_key"]})
        self.radarr = Api(cfg["radarr"]["url"] + "/api/v3", {"X-Api-Key": cfg["radarr"]["api_key"]})
        self.sonarr = Api(cfg["sonarr"]["url"] + "/api/v3", {"X-Api-Key": cfg["sonarr"]["api_key"]})

    # ---- Jellyseerr helpers -------------------------------------------------
    def all_requests(self):
        out, skip = [], 0
        while True:
            page = self.seerr.get("/request", take=100, skip=skip, filter="all", sort="added")
            out.extend(page["results"])
            skip += 100
            if skip >= page["pageInfo"]["results"]:
                return out

    def arr_for(self, media_type):
        return self.radarr if media_type == "movie" else self.sonarr
