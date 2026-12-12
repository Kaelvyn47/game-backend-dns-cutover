from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .cutover_manager import CutoverManager, CutoverRequest
from .infrai_dns import InfraiDnsClient, InfraiError, InfraiTransportError


def build_handler(manager: CutoverManager) -> type[BaseHTTPRequestHandler]:
    class CutoverHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            try:
                payload = self._read_json()
                if self.path == "/cutovers":
                    self._send(201, manager.plan(CutoverRequest.from_dict(payload)).public())
                    return
                parts = self.path.strip("/").split("/")
                if len(parts) == 3 and parts[0] == "cutovers":
                    actions = {
                        "prepare": manager.prepare,
                        "execute": manager.execute,
                        "rollback": manager.rollback,
                    }
                    action = actions.get(parts[2])
                    if action:
                        self._send(200, action(parts[1]).public())
                        return
                self._send(404, {"error": "route not found"})
            except (KeyError, TypeError, ValueError) as exc:
                self._send(400, {"error": str(exc)})
            except InfraiError as exc:
                status = exc.status if 400 <= exc.status < 500 else 502
                self._send(status, {"error": exc.code, "details": exc.details})
            except InfraiTransportError as exc:
                self._send(502, {"error": str(exc)})

        def _read_json(self) -> dict[str, Any]:
            size = int(self.headers.get("Content-Length", "0"))
            value = json.loads(self.rfile.read(size))
            if not isinstance(value, dict):
                raise ValueError("request body must be an object")
            return value

        def _send(self, status: int, body: dict[str, Any]) -> None:
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            return

    return CutoverHandler


def main() -> None:
    api_key = os.environ.get("INFRAI_API_KEY")
    if not api_key:
        raise SystemExit("Set INFRAI_API_KEY before starting the service")
    manager = CutoverManager(InfraiDnsClient(api_key))
    server = ThreadingHTTPServer(("127.0.0.1", 8080), build_handler(manager))
    print("game cutover service listening on http://127.0.0.1:8080")
    server.serve_forever()


if __name__ == "__main__":
    main()

