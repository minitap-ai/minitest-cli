"""Why a design cannot be read, and what to do about it."""

import httpx

from minitest_cli.utils.output import err_console, print_error

EXIT_GENERAL_ERROR = 1
EXIT_NETWORK_ERROR = 3
EXIT_NOT_FOUND = 4

FIGMA_SCOPES = "current_user:read, file_content:read and file_metadata:read"
FRAMES_HINT = "List the file's frames with `minitest design frames <link>` and use one of them."
_RECONNECT = (
    "Reconnect Figma in {settings} with a new personal access token that has the scopes "
    f"{FIGMA_SCOPES}, then run this again."
)

_FIXES = {
    "design_criteria_disabled": (
        "Ask Minitap to enable design criteria on this workspace; until then no scenario can be "
        "checked against a design."
    ),
    "figma_not_connected": (
        "Connect Figma in {settings} with a personal access token that has the scopes "
        f"{FIGMA_SCOPES}, then run this again."
    ),
    "figma_token_expired": _RECONNECT,
    "figma_no_access": (
        "The Figma account whose token is connected cannot open this file. Share the file with "
        "that account, or reconnect Figma in {settings} with a token of an account that can "
        "open it, and check the link points to the right file."
    ),
    "figma_file_not_found": (
        "Figma does not show this file to the account whose token is connected. Check the link, "
        "share the file with that account, or reconnect Figma in {settings} with a token of an "
        "account that can open it."
    ),
    "figma_frame_not_found": f"This frame is not in the file anymore. {FRAMES_HINT}",
    "figma_not_a_frame": (
        "The link points to a page, a section or a layer outside any frame, not a screen. "
        f"{FRAMES_HINT}"
    ),
    "figma_whole_file": f"A design criterion compares one screen. {FRAMES_HINT}",
    "figma_invalid_request": (
        "Pass a Figma link like https://www.figma.com/design/<file key>/<name>?node-id=<frame>, "
        "or the path of a PNG or JPEG image."
    ),
    "figma_rate_limited": "Figma is limiting requests right now. Retry in a minute.",
    "figma_unavailable": "Retry in a minute.",
    "design_not_an_image": "Pass a Figma link, or the path of a PNG or JPEG image.",
}
_EXIT_CODES = {
    "figma_file_not_found": EXIT_NOT_FOUND,
    "figma_frame_not_found": EXIT_NOT_FOUND,
    "figma_rate_limited": EXIT_NETWORK_ERROR,
    "figma_unavailable": EXIT_NETWORK_ERROR,
}
LISTS_FRAMES = frozenset({"figma_frame_not_found", "figma_not_a_frame", "figma_whole_file"})
NEEDS_SETTINGS = frozenset(
    {"figma_not_connected", "figma_token_expired", "figma_no_access", "figma_file_not_found"}
)


class DesignProblem(Exception):
    def __init__(self, code: str, message: str, *, file_key: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.file_key = file_key

    @property
    def exit_code(self) -> int:
        return _EXIT_CODES.get(self.code, EXIT_GENERAL_ERROR)

    def fix(self, settings_url: str) -> str:
        return _FIXES[self.code].format(settings=settings_url)


def design_problem(resp: httpx.Response, *, file_key: str | None = None) -> DesignProblem | None:
    """The design problem an error answer names, or None for any other error."""
    if resp.status_code < 400:
        return None
    try:
        body = resp.json()
    except ValueError:
        body = {}
    body = body if isinstance(body, dict) else {}
    message = str(body.get("message") or body.get("detail") or "")
    code = body.get("error")
    # The scenario and test-file APIs refuse a design with a plain 403 while the flag is off.
    if resp.status_code == 403 and "not enabled" in message:
        code = "design_criteria_disabled"
    if code not in _FIXES:
        return None
    if code == "figma_unavailable":
        # The server's text is the transport error between our services.
        message = "Figma could not be reached."
    return DesignProblem(str(code), message, file_key=file_key)


def print_problem(problem: DesignProblem, settings_url: str) -> None:
    print_error(problem.message)
    err_console.print(
        f"Fix: {problem.fix(settings_url)}", soft_wrap=True, markup=False, highlight=False
    )
