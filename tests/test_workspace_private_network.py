"""'private-network connector' against an in-memory testing-service."""

import base64
import json

import httpx
import pytest
from click import unstyle
from typer.testing import CliRunner

from minitest_cli.commands.workspace_private_network import app as pn_app
from tests._commit_transport import apps_list_response, cli_context, make_settings, routed
from tests._connector_server import AGENT, TENANT_ID, VPN, FakeConnectors

runner = CliRunner()
OVPN = "client\nremote vpn.corp.example 1194\nca /etc/openvpn/ca.crt\n"


@pytest.fixture
def server() -> FakeConnectors:
    return FakeConnectors()


@pytest.fixture
def ovpn(tmp_path):
    path = tmp_path / "staging.ovpn"
    path.write_text(OVPN)
    return str(path)


def _invoke(server, tmp_path, *args, json_mode=True, input=None, **settings):
    with (
        routed(server.handle),
        cli_context(make_settings(tmp_path, **settings), json_mode=json_mode),
    ):
        return runner.invoke(pn_app, ["connector", *args, "--tenant", TENANT_ID], input=input)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _stderr(result) -> str:
    return " ".join(unstyle(result.stderr).split())


def _sent(server, method, suffix):
    return [body for m, path, body in server.requests if m == method and path == suffix]


class TestList:
    def test_list_shows_both_kinds_with_their_state(self, server, tmp_path):
        result = _invoke(server, tmp_path, "list", json_mode=False)
        assert result.exit_code == 0, result.output
        out = unstyle(result.stdout)
        assert "QA Mac mini" in out and "online" in out
        assert "Staging VPN" in out and "error" in out

    def test_tenant_defaults_to_the_apps_workspace(self, server, tmp_path):
        settings = make_settings(tmp_path)

        def handle(request):
            if request.url.path == "/api/v1/apps":
                return apps_list_response(settings)
            return server.handle(request)

        with routed(handle), cli_context(settings):
            result = runner.invoke(pn_app, ["connector", "list"])
        assert result.exit_code == 0, result.output
        assert [c["name"] for c in json.loads(result.stdout)["connectors"]] == [
            "QA Mac mini",
            "Staging VPN",
        ]

    def test_get_vpn_in_error_explains_the_reason_in_plain_english(self, server, tmp_path):
        result = _invoke(server, tmp_path, "get", "staging vpn")
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout)["errorMessage"] == (
            "The VPN refused this username or password."
        )


class TestCreateAgent:
    def test_prints_token_once_with_dev_install_command(self, server, tmp_path):
        result = _invoke(
            server,
            tmp_path,
            "create",
            "--name",
            "Office",
            "--domain",
            "*.corp.example",
            json_mode=False,
            api_url="https://testing-service.dev.minitap.ai",
        )
        assert result.exit_code == 0, result.output
        assert "--token mtc_dev_secrettoken" in result.stdout
        assert "--allow '*.corp.example'" in result.stdout
        assert "--relay wss://connect.dev.minitap.ai/v1/connect" in result.stdout
        assert _sent(server, "POST", "/connectors") == [{"name": "Office"}]

    def test_vpn_options_need_kind_vpn(self, server, tmp_path, ovpn):
        result = _invoke(server, tmp_path, "create", "--name", "Office", "--profile", ovpn)
        assert result.exit_code == 1
        assert "--kind vpn" in _stderr(result)


class TestCreateVpn:
    def _create(self, server, tmp_path, ovpn, *extra, **kwargs):
        args = ["create", "--name", "Stg", "--kind", "vpn", "--protocol", "openvpn"]
        args += ["--profile", ovpn, "--username", "minitap", "--domain", "*.stg.corp.example"]
        args += ["--domain", "api.stg.corp.example", "--port", "8443", *extra]
        return _invoke(server, tmp_path, *args, **kwargs)

    def test_tests_then_creates_with_the_password_from_stdin(self, server, tmp_path, ovpn):
        result = self._create(server, tmp_path, ovpn, "--password-stdin", input="s3cret\n")
        assert result.exit_code == 0, result.output
        credentials = {
            "protocol": "openvpn",
            "profileBase64": _b64(OVPN.strip()),
            "username": "minitap",
            "password": "s3cret",
        }
        assert _sent(server, "POST", "/connectors/vpn/test") == [
            {**credentials, "probeHost": "api.stg.corp.example", "probePort": 8443}
        ]
        assert _sent(server, "POST", "/connectors") == [
            {
                "kind": "vpn",
                "name": "Stg",
                **credentials,
                "allowedDomains": ["*.stg.corp.example", "api.stg.corp.example"],
                "ports": [8443],
            }
        ]

    def test_a_profile_with_file_paths_never_travels_in_clear(self, server, tmp_path, ovpn):
        result = self._create(server, tmp_path, ovpn, "--password-stdin", input="s3cret\n")
        assert result.exit_code == 0, result.output
        assert all(
            b"/etc/openvpn" not in json.dumps(body).encode() for _, _, body in server.requests
        )

    def test_failed_test_saves_nothing(self, server, tmp_path, ovpn, monkeypatch):
        monkeypatch.setenv("MINITEST_VPN_PASSWORD", "wrong")
        server.test_result = {"ok": False, "reason": "dns_failed", "message": "NXDOMAIN"}
        result = self._create(server, tmp_path, ovpn)
        assert result.exit_code == 1
        assert "api.stg.corp.example doesn't resolve" in _stderr(result)
        assert _sent(server, "POST", "/connectors") == []

    def test_flag_off_says_not_available_yet(self, server, tmp_path, ovpn, monkeypatch):
        monkeypatch.setenv("MINITEST_VPN_PASSWORD", "s3cret")
        server.vpn_enabled = False
        result = self._create(server, tmp_path, ovpn)
        assert result.exit_code == 2
        assert "not available on this workspace yet" in _stderr(result)

    def test_openvpn_without_a_password_source_refuses(self, server, tmp_path, ovpn):
        result = self._create(server, tmp_path, ovpn)
        assert result.exit_code == 1
        assert "MINITEST_VPN_PASSWORD" in _stderr(result)
        assert server.requests == []

    def test_a_wildcard_probe_host_is_refused_before_any_call(self, server, tmp_path, ovpn):
        args = ["test", "--protocol", "wireguard", "--profile", ovpn, "--probe-host", "*.corp.ex"]
        result = _invoke(server, tmp_path, *args)
        assert result.exit_code == 1
        assert "not a *. wildcard" in _stderr(result)
        assert server.requests == []

    def test_wireguard_takes_no_username(self, server, tmp_path, ovpn):
        args = ["create", "--name", "Wg", "--kind", "vpn", "--protocol", "wireguard"]
        args += ["--profile", ovpn, "--username", "x", "--domain", "a.corp.example"]
        result = _invoke(server, tmp_path, *args)
        assert result.exit_code == 1
        assert "WireGuard takes no username" in _stderr(result)


class TestApiKey:
    def test_an_api_key_refused_by_the_server_says_to_log_in(self, server, tmp_path):
        def handle(request):
            return httpx.Response(403, json={"detail": "API keys cannot manage other keys"})

        settings = make_settings(tmp_path, token=None, api_key="mtk_abc")
        with routed(handle), cli_context(settings):
            result = runner.invoke(pn_app, ["connector", "list", "--tenant", TENANT_ID])
        assert result.exit_code == 2
        assert "run 'minitest auth login'" in _stderr(result)


class TestManage:
    def test_replace_credentials_probes_the_connectors_first_host(self, server, tmp_path, ovpn):
        args = ["replace-credentials", "Staging VPN", "--protocol", "wireguard"]
        result = _invoke(server, tmp_path, *args, "--profile", "-", input="[Interface]\n[Peer]\n")
        assert result.exit_code == 0, result.output
        assert _sent(server, "POST", "/connectors/vpn/test")[0]["probeHost"] == (
            "api.stg.corp.example"
        )
        assert _sent(server, "PUT", f"/connectors/{VPN['id']}/vpn-credentials") == [
            {"protocol": "wireguard", "profileBase64": _b64("[Interface]\n[Peer]")}
        ]

    def test_set_domains_patches_a_vpn_allowlist(self, server, tmp_path):
        args = ["set-domains", "Staging VPN", "--remove-domain", "*.stg.corp.example"]
        result = _invoke(server, tmp_path, *args, "--domain", "db.stg.corp.example")
        assert result.exit_code == 0, result.output
        assert _sent(server, "PATCH", f"/connectors/{VPN['id']}") == [
            {"allowedDomains": ["api.stg.corp.example", "db.stg.corp.example"], "ports": [443]}
        ]

    def test_rotate_token_refuses_a_vpn_connector(self, server, tmp_path):
        result = _invoke(server, tmp_path, "rotate-token", "Staging VPN", "--yes")
        assert result.exit_code == 1
        assert "replace-credentials" in _stderr(result)

    def test_revoke_needs_yes_then_deletes(self, server, tmp_path):
        assert _invoke(server, tmp_path, "revoke", "QA Mac mini").exit_code == 1
        result = _invoke(server, tmp_path, "revoke", "QA Mac mini", "--yes")
        assert result.exit_code == 0, result.output
        assert [c["name"] for c in server.connectors] == ["Staging VPN"]

    def test_activity_of_one_connector(self, server, tmp_path):
        result = _invoke(server, tmp_path, "activity", "QA Mac mini")
        assert result.exit_code == 0, result.output
        assert [e["connectorId"] for e in json.loads(result.stdout)] == [AGENT["id"]]
