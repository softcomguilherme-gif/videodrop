"""Convenience entry point to start the VideoDrop LAN server."""

import uvicorn

from backend.config import HOST, PORT

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host=HOST,
        port=PORT,
        log_level="info",
    )
