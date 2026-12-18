# Scheduled runs (`minitest schedules`)

A schedule is a rule on one app: **what runs** (the whole suite, tags minus
excluded scenarios, or picked scenarios), **where** (browsers on a URL or a
branch build; iOS / Android on the latest build, a fixed build, or a branch
build), **when** (a wall-clock time, weekdays, an IANA timezone) and **where
the report goes**. Each start creates an ordinary run; when it ends, an agent
writes one report (all clear, what is new since the schedule's previous run, or
why the night did not run) and sends it to a Slack channel, to workspace members
by email, to both, or nowhere: the report always stays in the schedule history
(`fires`).

## When to create one

- The user wants the app checked without anyone pressing Run: "every night",
  "every morning before standup", "watch production between releases".
- The team has no CI wiring, or wants to watch what users have (a fixed build,
  the production URL) rather than each commit. For per-commit checks, use
  `run from-commit` or the CI pattern instead.
- Do not create one to run something once: use `run start` / `run all`.

Ask where the report goes, and confirm it before saving:

- **Slack**: a channel ID (Slack: channel details, bottom of the About tab,
  `C…`), with `--slack-channel`.
- **Email**: workspace members only, by role (`--email-role admin`, every
  current and future admin) or by person (`--email-member jane@acme.com`, an
  email or user ID from `minitest --app $APP members list`). Emails outside the workspace
  are refused before anything is saved.
- **Nowhere**: neither flag. Valid; the report is only in `schedules fires`.
  Say so to the user.

If the user cares about something in particular (a flow, a tone, a length), put
it in `--report-prompt`; without one the agent uses the default prompt
(`defaultReportPrompt` in `schedules get --json`). Each start spends credits
like any run: say how many scenarios run per night (`preview`).

## Create, check, run now

All commands are app-scoped: the global `--json` and `--app` go before
`schedules`. A schedule is addressed by name (case-insensitive) or ID.

```bash
# Weekdays at 03:00 in this machine's timezone, tagged scenarios on desktop + Android Chrome
minitest --json --app $APP schedules create --name "Nightly sanity check" --at 03:00 \
  --tag Navigation --tag Content --exclude "Weather widget shows" \
  --url https://www.example.com --browser chrome --browser chrome:android \
  --slack-channel C0123ABCD --slack-channel-name minitap

# No Slack: email the admins and one member, with what the report should focus on
minitest --app $APP members list --role admin   # who would receive it
minitest --json --app $APP schedules create --name "Nightly" --at 03:00 --suite --ios \
  --email-role admin --email-member jane@acme.com \
  --report-prompt "Lead with checkout problems. Three bullets at most."

# Native: newest build that installs on Android, always the same iOS build, every day in Oslo
minitest --json --app $APP schedules create --name "Monitoring" --at 05:00 \
  --days every-day --timezone Europe/Oslo \
  --android --ios-build <build-id> --slack-channel C0123ABCD

# Several devices: the same --target spec as `run` (no build= or version= on schedules)
minitest --json --app $APP schedules create --name "iOS matrix" --at 03:00 \
  --target platform=ios,os=26 --target platform=ios,device=tablet,os=27 \
  --ios-build <build-id> --slack-channel C0123ABCD

# What tonight would run: scenario count, duration per target, builds it would pick
minitest --json --app $APP schedules preview "Nightly sanity check"

# Start one now through the same path as the nightly start (it sends the report too)
minitest --json --app $APP schedules run "Nightly sanity check"
```

`run` returns the fire: `{"status": "started", "batchId": …}` (follow it with
`batch get` / `run verdicts`), or `{"status": "skipped", "skipReason": …}`
when it could not start. A skipped fire is not a CLI error: exit code 0.

## Read what the nights did

```bash
minitest --json --app $APP schedules fires "Nightly sanity check" --limit 5
```

Newest first. Each started fire carries a `summary`: `outcome`
(`passed` / `warning` / `critical` / `errored` / `running`), `passed` /
`total` / `unchecked` checks, `issues[]` with `isNew` (not failing at the
schedule's previous run) — the rest are still open — `fixed[]`
(`{issueId, title}`: failed at the previous run, worked in this one) with
`fixedCount`, and what was tested (`testedBuilds[]`, `testedUrl`, each with
`isNew`). Open the run with its `batchId`. The human table shows New, Still
open and Fixed counts per night, and the report's subject.

Each fire also has a `report` once it is written: `{subject, body` (markdown)`,
writtenBy` (`agent`, or `template` when the agent failed and the default text
was sent)`, reportedAt}`, or `null`. Print one in full with
`schedules fires <schedule> --report <fire-or-run-id>`.

**A night that didn't run always has a reason**: `status: "skipped"` with
`skipReason` one of `out_of_credits`, `spend_limit`, `subscription_inactive`,
`no_build`, `build_failed`, `previous_still_running`, `no_scenarios`,
`url_unreachable`, `no_phone_free`, and details in `skipDetail`. Report the
reason; never read a missing run as all clear.

## Flags

| Section | Flags |
| --- | --- |
| Name | `--name` |
| When | `--at HH:MM`, `--days weekdays\|weekends\|every-day\|mon,wed,fri` (default weekdays), `--timezone Europe/Oslo` (default: the machine's timezone) |
| What runs | `--suite` (default), `--tag T` (repeatable) with `--exclude <scenario>` (repeatable), or `--scenario <name-or-id>` (repeatable) |
| Web | `--browser BROWSER[:SURFACE]` (`chrome`, `chrome:mobile`, `chrome:tablet`, `chrome:android`, `safari:ios`; default `chrome`), plus `--url URL` or `--web-branch BRANCH` |
| Native | `--ios` / `--android` (latest build that installs), `--ios-build ID` / `--android-build ID` (fixed), `--ios-branch B` / `--android-branch B` (build the branch first), `--<platform>-physical`, `--<platform>-device-type phone\|tablet` |
| Targets | `--target key=value,...` (repeatable) or `--targets-file F`, the `run` spec without `build=` and `version=`: builds come from the Native flags (default: latest). A platform a `--target` names gets exactly its targets; do not combine it with that platform's `--*-physical` / `--*-device-type` |
| Report | `--slack-channel ID`, `--slack-channel-name NAME` or `--no-slack`; `--email-role owner\|admin\|user\|viewer` and `--email-member <email-or-user-id>` (both repeatable); `--report-prompt TEXT` or `--report-prompt-file F` (empty: the default prompt); `--post-all-clear/--no-post-all-clear` (default on, applies to every output) |
| Agents | `--from-file schedule.json\|yaml`: the shape `schedules get --json` prints (read-only fields are ignored); flags override its fields |

`update <schedule>` changes only what you pass: a scope flag replaces what
runs, any `--<platform>-*` flag redefines that platform, `--browser` replaces
the browsers, `--drop web|ios|android` removes one, `--no-slack` removes the
channel. `--email-*` flags add recipients; `--drop-email-member` /
`--drop-email-role` remove some, `--clear-email` removes all. All branch sources
of one schedule must build the same branch.

## Other commands

```bash
minitest --json --app $APP schedules list
minitest --json --app $APP schedules get "Nightly sanity check"
minitest --json --app $APP schedules pause "Nightly sanity check"     # resume: same shape
minitest --json --app $APP schedules delete "Nightly sanity check" --yes
minitest --json --app $APP schedules restore <schedule-id>            # undo a delete
```

`delete` exits 1 without `--yes`; it never prompts. Past runs of a deleted
schedule stay on the Runs page.

On a workspace or server without scheduled runs, every command exits 4 with
`Scheduled runs are not available on this workspace yet.`
