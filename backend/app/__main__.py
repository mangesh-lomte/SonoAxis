"""Cross-platform module entrypoint for launching the SonoAxis backend server."""

import argparse
import uvicorn

from backend.app.core.config import settings


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the SonoAxis Clinical Ultrasound Server.")
    parser.add_argument("--host", default=None, help="Bind host (defaults to SONOVOICE_HOST / 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (defaults to SONOVOICE_PORT / 8000)")
    args = parser.parse_args()

    uvicorn.run(
        "backend.app.main:app",
        host=args.host or settings.HOST,
        port=args.port or settings.PORT,
        workers=1,
        proxy_headers=settings.PROXY_HEADERS,
        forwarded_allow_ips=settings.FORWARDED_ALLOW_IPS,
        log_level="debug" if settings.DEBUG else "info",
    )


if __name__ == "__main__":
    main()
