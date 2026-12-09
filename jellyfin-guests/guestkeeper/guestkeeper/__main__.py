"""guestkeeper: python -m guestkeeper {setup|run|cleanup|eta}"""
import os
import sys
import threading
import time
import traceback

import yaml

from . import cleanup, eta_watch, setup_users, web
from .clients import Clients


def load():
    with open(os.environ.get("GUESTKEEPER_CONFIG", "/config/config.yaml")) as f:
        cfg = yaml.safe_load(f)
    return Clients(cfg), cfg


def every(seconds, fn, *args):
    def loop():
        while True:
            try:
                fn(*args)
            except Exception:
                traceback.print_exc()
            time.sleep(seconds)
    threading.Thread(target=loop, daemon=True).start()


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    c, cfg = load()
    if cmd == "setup":
        setup_users.run(c, cfg)
    elif cmd == "cleanup":
        cleanup.run(c, cfg)
    elif cmd == "eta":
        eta_watch.run(c, cfg)
    elif cmd == "run":
        if cfg.get("dry_run", True):
            print("DRY RUN: nothing will be deleted (set dry_run: false in config.yaml)")
        every(60, eta_watch.run, c, cfg)          # check download ETAs every minute
        every(3600, cleanup.run, c, cfg)          # retention sweep hourly
        web.serve(c, cfg, int(os.environ.get("PORT", 8080)))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
