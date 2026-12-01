"""In-memory testing-service for the workspace private-network connector routes."""

import json
import re
from typing import Any

import httpx

TENANT_ID = "92a7a284-7c32-41f4-bb79-2e1a95c69c5a"
BASE = f"/api/v1/tenants/{TENANT_ID}/private-network"
AGENT = {
    "id": "c0000000-0000-0000-0000-000000000001",
    "name": "QA Mac mini",
    "kind": "agent",
    "vpnProtocol": None,
    "gateway": None,
    "status": "online",
    "tokenPrefix": "mtc_dev_ab",
    "instances": [
        {
            "instanceId": "i-1",
            "hostname": "qa-mini",
            "os": "darwin",
            "arch": "arm64",
            "version": "1.4.0",
            "publicIp": "203.0.113.7",
            "allowedDomains": ["*.pnqa.internal"],
            "ports": [443],
            "sessions": 2,
            "connectedAt": "2026-12-01T09:00:00Z",
            "lastSeenAt": "2026-12-01T09:05:00Z",
        }
    ],
    "createdBy": None,
    "createdAt": "2026-11-20T09:00:00Z",
    "rotatedAt": None,
    "lastSeenAt": "2026-12-01T09:05:00Z",
}
VPN = {
    **AGENT,
    "id": "c0000000-0000-0000-0000-000000000002",
    "name": "Staging VPN",
    "kind": "vpn",
    "vpnProtocol": "openvpn",
    "status": "offline",
    "instances": [],
    "allowedDomains": ["api.stg.corp.example", "*.stg.corp.example"],
    "ports": [443],
    "gateway": {
        "phase": "error",
        "reason": "wrong_credentials",
        "message": "AUTH_FAILED",
        "lastConnectedAt": None,
    },
}


class FakeConnectors:
    def __init__(self) -> None:
        self.connectors: list[dict[str, Any]] = [dict(AGENT), dict(VPN)]
        self.vpn_enabled = True
        self.test_result: dict[str, Any] = {"ok": True, "reason": None, "message": None}
        self.requests: list[tuple[str, str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        self.requests.append((method, path.removeprefix(BASE), body))
        vpn_route = (
            path.endswith(("/vpn/test", "/vpn-credentials")) or (body or {}).get("kind") == "vpn"
        )
        if vpn_route and not self.vpn_enabled:
            return httpx.Response(
                403,
                json={"detail": "VPN credentials are not available on this workspace yet"},
            )
        if path == f"{BASE}/connectors":
            if method == "POST":
                return self._create(body or {})
            return httpx.Response(200, json={"available": True, "connectors": self.connectors})
        if path == f"{BASE}/connectors/vpn/test":
            return httpx.Response(200, json=self.test_result)
        if path == f"{BASE}/events":
            return httpx.Response(200, json=self._events(request))
        match = re.fullmatch(rf"{BASE}/connectors/([^/]+)(/.*)?", path)
        connector = match and next((c for c in self.connectors if c["id"] == match[1]), None)
        if not match or not connector:
            return httpx.Response(404, json={"detail": f"unexpected {method} {path}"})
        return self._on_connector(connector, method, match[2] or "", body)

    def _create(self, body: dict[str, Any]) -> httpx.Response:
        if body.get("kind") == "vpn":
            created = {
                **VPN,
                "id": "c0000000-0000-0000-0000-000000000003",
                "name": body["name"],
                "vpnProtocol": body["protocol"],
                "allowedDomains": body["allowedDomains"],
                "ports": body["ports"],
                "gateway": {**VPN["gateway"], "phase": "pending", "reason": None, "message": None},
            }
            self.connectors.append(created)
            return httpx.Response(201, json=created)
        created = {**AGENT, "id": "c0000000-0000-0000-0000-000000000004", "name": body["name"]}
        self.connectors.append(created)
        return httpx.Response(201, json={**created, "token": "mtc_dev_secrettoken"})

    def _on_connector(
        self, connector: dict[str, Any], method: str, suffix: str, body: Any
    ) -> httpx.Response:
        if suffix == "/rotate-token":
            return httpx.Response(200, json={**connector, "token": "mtc_dev_newtoken"})
        if suffix == "/vpn-credentials":
            if connector["kind"] != "vpn":
                return httpx.Response(409, json={"detail": "Not a VPN connector"})
            return httpx.Response(200, json=connector)
        if method == "DELETE":
            self.connectors.remove(connector)
            return httpx.Response(204)
        if method == "PATCH":
            connector.update(body)
        return httpx.Response(200, json=connector)

    def _events(self, request: httpx.Request) -> list[dict[str, Any]]:
        connector_id = request.url.params.get("connectorId")
        events = [
            {
                "id": f"e{i}",
                "event": event,
                "connectorId": c["id"],
                "appId": None,
                "actorUserId": None,
                "actorIp": "198.51.100.1",
                "details": {},
                "createdAt": "2026-12-01T10:00:00Z",
            }
            for i, (event, c) in enumerate(
                [("connector_created", AGENT), ("connector_renamed", VPN)]
            )
        ]
        return [e for e in events if not connector_id or e["connectorId"] == connector_id]
