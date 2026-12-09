"""One-shot (idempotent) setup:

* creates the guest Jellyfin users with access to the allowed libraries only
* imports them into Jellyseerr with request permission
* sets Jellyfin's library scan to run every N minutes
"""
import secrets
import string

TICKS_PER_MINUTE = 60 * 10_000_000


def _password():
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(16))


def guest_policy(policy, folder_ids):
    """Lock a Jellyfin user policy down to playback of the given libraries."""
    policy = dict(policy)
    policy.update(
        IsAdministrator=False,
        IsHidden=True,                 # don't show on the login screen
        IsDisabled=False,
        EnableRemoteAccess=True,
        EnableMediaPlayback=True,
        EnableAudioPlaybackTranscoding=True,
        EnableVideoPlaybackTranscoding=True,
        EnablePlaybackRemuxing=True,
        EnableAllFolders=False,
        EnabledFolders=list(folder_ids),
        EnableAllChannels=False,
        EnabledChannels=[],
        EnableLiveTvAccess=False,
        EnableLiveTvManagement=False,
        EnableContentDeletion=False,
        EnableContentDeletionFromFolders=[],
        EnableContentDownloading=False,
        EnableSyncTranscoding=False,
        EnableCollectionManagement=False,
        EnableSubtitleManagement=False,
        EnableLyricManagement=False,
        EnablePublicSharing=False,
        EnableSharedDeviceControl=False,
        EnableRemoteControlOfOtherUsers=False,
        EnableAllDevices=True,
    )
    return policy


def allowed_folder_ids(c, names):
    folders = c.jellyfin.get("/Library/VirtualFolders")
    by_name = {f["Name"]: f["ItemId"] for f in folders}
    missing = [n for n in names if n not in by_name]
    if missing:
        raise SystemExit(f"Libraries not found in Jellyfin: {missing}. Have: {sorted(by_name)}")
    return [by_name[n] for n in names]


def ensure_jellyfin_users(c, cfg, folder_ids):
    existing = {u["Name"].lower(): u for u in c.jellyfin.get("/Users")}
    created, ids = {}, {}
    for g in cfg["guests"]:
        user = existing.get(g["username"].lower())
        if user is None:
            pw = _password()
            user = c.jellyfin.post("/Users/New", {"Name": g["username"], "Password": pw})
            created[g["username"]] = pw
            user = c.jellyfin.get(f"/Users/{user['Id']}")
        c.jellyfin.post(f"/Users/{user['Id']}/Policy", guest_policy(user["Policy"], folder_ids))
        ids[g["username"]] = user["Id"]
        print(f"jellyfin: {g['username']} ok (libraries: {', '.join(cfg['allowed_libraries'])})")
    return ids, created


def ensure_seerr_users(c, cfg, jf_ids):
    seerr_users = c.seerr.get("/user", take=500)["results"]
    known = {u.get("jellyfinUserId") for u in seerr_users}
    to_import = [i for i in jf_ids.values() if i not in known]
    if to_import:
        c.seerr.post("/user/import-from-jellyfin", {"jellyfinUserIds": to_import})
        seerr_users = c.seerr.get("/user", take=500)["results"]
    by_jf = {u.get("jellyfinUserId"): u for u in seerr_users}
    for name, jf_id in jf_ids.items():
        u = by_jf.get(jf_id)
        if not u:
            print(f"jellyseerr: WARNING could not find imported user {name}")
            continue
        c.seerr.post(f"/user/{u['id']}/settings/permissions",
                     {"permissions": cfg.get("jellyseerr_permissions", 160)})
        print(f"jellyseerr: {name} ok (can request)")


def set_scan_interval(c, minutes):
    tasks = c.jellyfin.get("/ScheduledTasks")
    task = next((t for t in tasks if t.get("Key") == "RefreshLibrary"), None)
    if not task:
        raise SystemExit("Could not find Jellyfin's 'Scan Media Library' task")
    c.jellyfin.post(f"/ScheduledTasks/{task['Id']}/Triggers",
                    [{"Type": "IntervalTrigger", "IntervalTicks": minutes * TICKS_PER_MINUTE}])
    print(f"jellyfin: library scan every {minutes} min")


def run(c, cfg):
    folder_ids = allowed_folder_ids(c, cfg["allowed_libraries"])
    jf_ids, created = ensure_jellyfin_users(c, cfg, folder_ids)
    ensure_seerr_users(c, cfg, jf_ids)
    set_scan_interval(c, cfg.get("library_scan_minutes", 2))
    if created:
        print("\nNew accounts. Send each person their password privately; it is not stored anywhere:")
        for name, pw in created.items():
            print(f"  {name:15} {pw}")
