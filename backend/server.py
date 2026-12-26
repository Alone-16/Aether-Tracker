"""
backend/server.py
Dual-port HTTP server runner for Aether Tracker.

Enables seamless access via:
  - http://aethertracker.com (standard HTTP port 80 - no port needed in browser)
  - http://127.0.0.1:8000     (standard local port)
"""
import asyncio
import logging
import os
import signal
import socket
import sys
from typing import List

import uvicorn
from backend.config import HOST, PORT

logger = logging.getLogger("backend.server")


def is_port_available(host: str, port: int) -> bool:
    """Check if a TCP port is free to bind on the given host."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


async def serve_dual():
    host = os.environ.get("HOST", HOST)
    primary_port = int(os.environ.get("PORT", PORT))
    web_port = int(os.environ.get("WEB_PORT", 80))

    ports_to_bind: List[int] = []

    # 1. Attempt web_port (80)
    if is_port_available(host, web_port):
        ports_to_bind.append(web_port)
    else:
        logger.warning(
            "Port %d is already in use or unavailable. Direct access via http://aethertracker.com may require :8000.",
            web_port,
        )

    # 2. Attempt primary_port (8000)
    if primary_port not in ports_to_bind:
        if is_port_available(host, primary_port):
            ports_to_bind.append(primary_port)
        else:
            logger.warning("Port %d is already in use or unavailable.", primary_port)

    if not ports_to_bind:
        logger.error("No ports available (tried %d and %d). Exiting.", web_port, primary_port)
        sys.exit(1)

    print("=" * 60)
    print("  Aether Tracker — Server Active")
    print("=" * 60)
    for p in ports_to_bind:
        if p == 80:
            print("  [*] Web:   http://aethertracker.com  (or http://localhost)")
        else:
            print(f"  [*] Local: http://127.0.0.1:{p}  (or http://localhost:{p})")
    print("  [*] Press Ctrl+C to stop the server.")
    print("=" * 60)
    print()

    servers: List[uvicorn.Server] = []
    for p in ports_to_bind:
        cfg = uvicorn.Config(
            "backend.main:app",
            host=host,
            port=p,
            log_level=os.environ.get("LOG_LEVEL", "info").lower(),
            reload=False,
            access_log=False,
        )
        servers.append(uvicorn.Server(cfg))

    tasks = [asyncio.create_task(s.serve()) for s in servers]

    def stop_all(*_):
        for s in servers:
            s.should_exit = True

    loop = asyncio.get_running_loop()
    for sig in (getattr(signal, "SIGINT", None), getattr(signal, "SIGTERM", None)):
        if sig is not None:
            try:
                loop.add_signal_handler(sig, stop_all)
            except (NotImplementedError, RuntimeError):
                pass

    try:
        await asyncio.gather(*tasks)
    except (asyncio.CancelledError, KeyboardInterrupt):
        stop_all()
        await asyncio.gather(*tasks, return_exceptions=True)


def main():
    try:
        asyncio.run(serve_dual())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
