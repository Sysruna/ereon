"""CLI entrypoint for EreOn v1.0 thin gateway and dual-mode workspace."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .registry import ServiceRegistry
from .server import DEFAULT_REGISTRY, create_server, load_endpoints_from_env


def main() -> int:
    p = argparse.ArgumentParser(prog="ereon", description="Thin MSA orchestrator gateway and dual-mode workspace.")
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("serve")
    sp.add_argument("--host", default=os.environ.get("EREON_HOST", "127.0.0.1"))
    sp.add_argument("--port", type=int, default=int(os.environ.get("EREON_PORT", "8080")))
    sp.add_argument("--registry", default=os.environ.get("EREON_REGISTRY", str(DEFAULT_REGISTRY)))
    args = p.parse_args()

    reg = ServiceRegistry(Path(args.registry), endpoints=load_endpoints_from_env())
    srv = create_server(reg, host=args.host, port=args.port)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
