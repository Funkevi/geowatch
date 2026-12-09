"""Command line: python -m geowatch <command>

  serve                         start dashboard + API + automatic scheduler
  add NAME minlon minlat maxlon maxlat [--every DAYS] [--concessions F] [--protected F]
  run AOI_ID [--baseline START END --current START END]
  run-due                       run every AOI whose interval has elapsed (for cron/Task Scheduler)
  list                          list watched areas
"""

from __future__ import annotations

import argparse
import json
import logging
from datetime import date
from pathlib import Path

from . import monitor, store


def _geojson(path):
    return json.loads(Path(path).read_text()) if path else None


def _lan_ips() -> list[str]:
    import socket

    main_ip = None
    try:  # the address used for outgoing traffic is almost always the one the phone can reach
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            main_ip = sock.getsockname()[0]
    except OSError:
        pass
    if main_ip and not main_ip.startswith("127."):
        return [main_ip]
    try:
        return sorted({i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                       if not i[4][0].startswith("127.")})
    except OSError:
        return []


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="geowatch")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--lan", action="store_true",
                   help="let phones and other computers on your network open GeoWatch")
    s.add_argument("--cert", help="TLS certificate file (serves https)")
    s.add_argument("--key", help="TLS private key file")

    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("bbox", nargs=4, type=float, metavar=("MINLON", "MINLAT", "MAXLON", "MAXLAT"))
    a.add_argument("--every", type=int, default=7, help="re-check interval in days")
    a.add_argument("--concessions", help="GeoJSON of licensed mining concessions")
    a.add_argument("--protected", help="GeoJSON of protected areas")

    r = sub.add_parser("run")
    r.add_argument("aoi_id", type=int)
    r.add_argument("--baseline", nargs=2, type=date.fromisoformat)
    r.add_argument("--current", nargs=2, type=date.fromisoformat)

    sub.add_parser("run-due")
    sub.add_parser("list")

    args = p.parse_args()
    store.init()

    if args.cmd == "serve":
        import uvicorn
        from .config import settings

        host = "0.0.0.0" if args.lan else args.host
        scheme = "https" if args.cert else "http"
        if host not in ("127.0.0.1", "localhost", "::1"):
            if not settings.access_token:
                print("WARNING: GeoWatch is reachable from other devices without a password. "
                      "Set GW_ACCESS_TOKEN to require an access code.")
            for ip in _lan_ips():
                print(f"Open on your phone (same Wi-Fi): {scheme}://{ip}:{args.port}")
        print(f"Open on this computer: {scheme}://localhost:{args.port}")
        uvicorn.run("geowatch.api:app", host=host, port=args.port,
                    ssl_certfile=args.cert, ssl_keyfile=args.key, proxy_headers=True,
                    forwarded_allow_ips="*")
    elif args.cmd == "add":
        from .config import settings
        from .imagery import bbox_area_m2

        km2 = bbox_area_m2(tuple(args.bbox)) / 1e6
        if km2 > settings.max_area_km2:
            raise SystemExit(f"Area is {km2:,.0f} km²; the limit is {settings.max_area_km2:,.0f} km². "
                             "Use a smaller box or several areas.")
        aoi = store.create_aoi(args.name, args.bbox, _geojson(args.concessions),
                               _geojson(args.protected), args.every)
        print(f"Added AOI {aoi['id']}: {aoi['name']}")
    elif args.cmd == "run":
        run = monitor.run_aoi(args.aoi_id, tuple(args.baseline) if args.baseline else None,
                              tuple(args.current) if args.current else None)
        print(f"Run {run['id']}: {run['status']}  output: {run['output_dir']}")
        if run["status"] == "done":
            print(json.dumps(run["stats"]["findings_by_type"], indent=1))
        else:
            print(run["error"])
    elif args.cmd == "run-due":
        monitor.run_due()
    elif args.cmd == "list":
        for x in store.list_aois():
            print(f"{x['id']:>3}  {x['name']:<30} every {x['interval_days']}d  "
                  f"last run {x['last_run_at'] or 'never'}  bbox {x['bbox']}")


if __name__ == "__main__":
    main()
