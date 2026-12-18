"""Schedule reports from the CLI: optional Slack, email recipients, prompt, `members list`."""

import json

import httpx
from typer.testing import CliRunner

from minitest_cli.commands import members, schedules
from tests._commit_transport import cli_context, make_settings, routed
from tests.test_schedules_commands import APP, SAVED_ID, SCHEDULES, FakeBackend, _fire

runner = CliRunner()

JANE = "0b6f3a51-0000-4000-8000-00000000ja01"
OMAR = "0b6f3a51-0000-4000-8000-00000000om02"
MEMBERS = [
    {"userId": JANE, "email": "jane@acme.com", "role": "admin"},
    {"userId": OMAR, "email": "omar@acme.com", "role": "viewer"},
]


class ReportBackend(FakeBackend):
    members_route = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/v1/apps/{APP}/members":
            self.requests.append(request)
            if not self.members_route:
                return httpx.Response(404, json={"detail": "Not Found"})
            return httpx.Response(200, json=MEMBERS)
        return super().__call__(request)


def _invoke(tmp_path, backend, app, args, *, json_mode=False):
    with cli_context(make_settings(tmp_path), json_mode=json_mode), routed(backend):
        return runner.invoke(app, args)


def _schedules(tmp_path, backend, args, **kwargs):
    return _invoke(tmp_path, backend, schedules.app, args, **kwargs)


class TestCreateWithoutSlack:
    def test_email_recipients_and_prompt_are_stored_and_shown(self, tmp_path):
        backend = ReportBackend()

        result = _schedules(
            tmp_path,
            backend,
            [
                "create", "--name", "Nightly", "--at", "03:00", "--suite", "--ios",
                "--email-role", "admin", "--email-member", "Jane@acme.com",
                "--report-prompt", "Focus on checkout.\nKeep it short.",
            ],
        )  # fmt: skip

        assert result.exit_code == 0, result.output
        [posted] = backend.sent("POST", SCHEDULES)
        assert posted["emailRecipients"] == {"userIds": [JANE], "roles": ["admin"]}
        assert posted["reportPrompt"] == "Focus on checkout.\nKeep it short."
        assert "slackChannelId" not in posted and "slackChannelName" not in posted
        assert "email to admins, jane@acme.com" in result.stdout
        assert "Prompt:     Focus on checkout.…" in result.stdout

    def test_an_email_outside_the_workspace_fails_before_the_schedule_is_sent(self, tmp_path):
        backend = ReportBackend()

        result = _schedules(
            tmp_path,
            backend,
            ["create", "--name", "n", "--at", "03:00", "--ios", "--email-member", "bob@other.io"],
        )

        assert result.exit_code == 1
        assert "bob@other.io is not a member of this workspace" in result.stderr
        assert [r.url.path for r in backend.requests] == [f"/api/v1/apps/{APP}/members"]

    def test_slack_channel_and_no_slack_together_are_refused(self, tmp_path):
        backend = ReportBackend()

        result = _schedules(
            tmp_path,
            backend,
            ["create", "--name", "n", "--at", "03:00", "--ios",
             "--slack-channel", "C1", "--no-slack"],
        )  # fmt: skip

        assert result.exit_code == 1
        assert backend.requests == []


class TestUpdateReport:
    def test_no_slack_clears_the_channel(self, tmp_path):
        backend = ReportBackend()

        result = _schedules(tmp_path, backend, ["update", SAVED_ID, "--no-slack"])

        assert result.exit_code == 0, result.output
        assert backend.sent("PATCH", f"{SCHEDULES}/{SAVED_ID}") == [
            {"slackChannelId": None, "slackChannelName": None}
        ]
        assert "Report:     no Slack, no email" in result.stdout

    def test_email_flags_edit_the_saved_recipients(self, tmp_path):
        backend = ReportBackend()
        backend.schedules[0]["emailRecipients"] = {"userIds": [JANE], "roles": ["admin"]}

        dropped = _schedules(
            tmp_path,
            backend,
            ["update", SAVED_ID, "--drop-email-member", "jane@acme.com", "--email-role", "owner",
             "--email-member", OMAR],
        )  # fmt: skip
        cleared = _schedules(tmp_path, backend, ["update", SAVED_ID, "--clear-email"])

        assert dropped.exit_code == cleared.exit_code == 0, dropped.output
        patches = backend.sent("PATCH", f"{SCHEDULES}/{SAVED_ID}")
        assert [body["emailRecipients"] for body in patches] == [
            {"userIds": [OMAR], "roles": ["admin", "owner"]},
            {"userIds": [], "roles": []},
        ]

    def test_prompt_comes_from_a_file_and_an_empty_one_restores_the_default(self, tmp_path):
        backend = ReportBackend()
        prompt = tmp_path / "prompt.md"
        prompt.write_text("Lead with regressions.\n")

        from_file = _schedules(
            tmp_path, backend, ["update", SAVED_ID, "--report-prompt-file", str(prompt)]
        )
        reset = _schedules(tmp_path, backend, ["update", SAVED_ID, "--report-prompt", ""])

        assert from_file.exit_code == reset.exit_code == 0, from_file.output
        assert backend.sent("PATCH", f"{SCHEDULES}/{SAVED_ID}") == [
            {"reportPrompt": "Lead with regressions."},
            {"reportPrompt": None},
        ]
        assert "Prompt:     default" in reset.stdout


class TestFireReports:
    def test_fires_show_the_subject_and_report_prints_the_full_text(self, tmp_path, monkeypatch):
        monkeypatch.setenv("COLUMNS", "250")
        backend = ReportBackend()
        report = {
            "subject": "Nightly: 2 new problems",
            "body": "## Checkout\nThe pay button is gone.",
            "writtenBy": "agent",
            "reportedAt": "2026-10-23T02:10:00Z",
        }
        backend.fires = [_fire(report=report), _fire(id="f0", batchId="b0")]

        table = _schedules(tmp_path, backend, ["fires", "Nightly sanity check"])
        full = _schedules(tmp_path, backend, ["fires", SAVED_ID, "--report", "f1"])
        unknown = _schedules(tmp_path, backend, ["fires", SAVED_ID, "--report", "nope"])

        assert table.exit_code == 0, table.output
        assert "Nightly: 2 new problems" in table.stdout
        assert full.exit_code == 0, full.output
        assert full.stdout == "Nightly: 2 new problems\n\n## Checkout\nThe pay button is gone.\n"
        assert "written by the report agent" in full.stderr
        assert unknown.exit_code == 1


class TestMembersList:
    def test_role_filter_lists_only_admins(self, tmp_path):
        backend = ReportBackend()

        # A one-command Typer runs it directly: this is `minitest members list --role admin`.
        result = _invoke(tmp_path, backend, members.app, ["--role", "admin"], json_mode=True)

        assert result.exit_code == 0, result.output
        assert [m["email"] for m in json.loads(result.stdout)] == ["jane@acme.com"]

    def test_app_can_also_follow_the_command(self, tmp_path):
        backend = ReportBackend()

        result = _invoke(tmp_path, backend, members.app, ["--app", APP], json_mode=True)

        assert result.exit_code == 0, result.output
        assert [r.url.path for r in backend.requests] == [f"/api/v1/apps/{APP}/members"]

    def test_an_older_server_without_the_members_route_says_so(self, tmp_path):
        backend = ReportBackend()
        backend.members_route = False

        result = _invoke(tmp_path, backend, members.app, ["--role", "admin"])

        assert result.exit_code == 4
        assert "Listing members is not available on this server yet." in result.stderr
