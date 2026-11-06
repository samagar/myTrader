"""Run the dashboard:   python -m mytrader [--demo]

--demo uses scripted data: no keys, no network, and nothing saved.
"""
import argparse
import ipaddress
import logging
import sys

import uvicorn

from mytrader.api.app import create_app
from mytrader.config import load_settings
from mytrader.container import Container


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--demo", action="store_true", help="run on scripted sample data")
    args = parser.parse_args(argv)
    settings = load_settings(use_env_file=not args.demo)
    host, port = settings.server.host, settings.server.port
    if not is_loopback(host):
        print(f"Refusing to start: server.host {host!r} is not a loopback address.", file=sys.stderr)
        return 2
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("mytrader").setLevel(logging.INFO)
    container = Container.demo(settings) if args.demo else Container.real(settings)
    uvicorn.run(create_app(settings, container), host=host, port=port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
