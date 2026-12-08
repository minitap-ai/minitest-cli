# Design criteria (`minitest df design`, `design frames`, `run design`)

A **design criterion** checks that a screen looks like its design: a frame of a
Figma file, or an uploaded screenshot of the design. During a run the tester
captures the screen where the scenario reaches it; when the run ends the capture
is compared with the design and the criterion gets a verdict (`passed`,
`warning` or `critical`) with the list of differences.

Design criteria exist only on workspaces with design criteria enabled. Every
command below answers "Design criteria are not enabled on this workspace" when
they are not; then no scenario can check a design, and a text criterion such as
"the screen matches the Figma" checks nothing: the tester never sees the design.

## Write one into a draft

```bash
# Add: the scenario must reach the screen; the design criterion checks it there
minitest --json --app $APP df design $DF --scenario <scenario id> \
  --design "https://www.figma.com/design/<file key>/<name>?node-id=1-37"

# From a screenshot of the design (PNG or JPEG), uploaded as the reference
minitest --json --app $APP df design $DF --scenario <scenario id> --design uploads/cart.png

# Change one: its design is replaced by the one you pass
minitest --json --app $APP df design $DF --criterion <criterion id> \
  --design "<figma frame link>" --match layout_copy_style --pin
```

- `--scenario` takes a live scenario id or the id of a scenario the draft
  created (the `created` map of `df apply`). Create the scenario first, with the
  steps that reach the screen in its description or its text criteria; a
  scenario may hold only design criteria.
- `--match` is how strict the comparison is:
  - `layout`: the same elements, in the same place;
  - `layout_copy` (default): also the same texts;
  - `layout_copy_style`: also colors, font sizes and weights. Figma only: an
    uploaded screenshot is judged on layout and copy.
- `--pin` compares with the frame as it is now (the file's current version).
  The default, `--follow`, compares with the latest version of the frame at each
  run.
- `--ios`, `--android`, `--web` give one platform its own design; the others use
  `--design`.
- A link to a layer inside a frame resolves to that frame.

In a changeset, `criterion.create` and `criterion.edit` accept the same design
as a `design` object (`{"strictness", "source", "platformSources"}`, where a
source is `{"type": "figma", "fileKey", "nodeId", "frameName", "page",
"versionId"}` or `{"type": "upload", "testFileId"}`) instead of `content`, and a
`story.create` criterion may be `{"design": {...}}`. `df design` builds that for
you from a link or an image; `df show --view diff` reads design criteria back
with their design. A design never goes on a text criterion: delete the text
criterion and add a design one.

## Pick a frame

```bash
minitest --json --app $APP design frames "<figma link or file key>"
```

Lists the file's frames with their page and a link to each. Given a frame link,
`linked` is the frame it points to; given a link to a page or a loose layer, it
says so and still lists the frames. Use it when the user gives a link to the
whole file, a page, or a frame that moved.

## When Figma refuses

Each refusal prints what happened and a `Fix:` line. Pass both on to the user;
never fall back to a text criterion.

| Problem | Fix the command prints | Exit |
| ------- | ---------------------- | ---- |
| Design criteria not enabled | Ask Minitap to enable them | 1 |
| Figma not connected | Connect Figma in `<webapp>/t/<workspace>/settings/integrations` with a personal access token with the scopes current_user:read, file_content:read, file_metadata:read | 1 |
| Token expired, revoked or missing a scope | Reconnect Figma there with a new token with those three scopes | 1 |
| File not visible to the token's account | Share the file with that account, or connect a token of an account that can open it; check the link | 1 or 4 |
| Link to a page, a section, a layer outside any frame, or the whole file | Pick a frame: the command lists them with their links | 1 |
| Frame no longer in the file | Pick a frame: the command lists them | 4 |
| Figma unreachable or limiting requests | Retry in a minute | 3 |

## Read the comparison of a run

```bash
minitest --json --app $APP run design <scenario run id> [--platform ios]
```

One entry per design criterion and platform: the criterion `status`, and its
`design` with `status` (`captured`: compared when the run ends; `evaluated`;
`failed` with `failureReason`), `verdict`, `strictness`, the `source` it was
compared with, signed `referenceUrl` / `observedUrl` images, and `differences`.
Each difference has a `kind` (`missing`, `copy`, `color`, `spacing`,
`typography`), a `title`, what the `design` and the `app` show, and a
`severity`: `breaks` (fails the criterion at its strictness), `minor`, or
`accepted` (a reviewer said the app is right). Explain them in product words:
what the user sees on the app against what the design shows.
