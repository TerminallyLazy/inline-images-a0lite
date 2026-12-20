"""Show image parts only when they enter the live conversation."""

import os
import sys

from core import ui
from core.extensions import Call, after, extensible
from extensions import input as box, progress, session

from .. import renderer

pending: list[str] = []  # compact tool marks do not reach scrollback until the next write


@extensible
def preview(url: str) -> None:
    """Put graphics controls above the prompt, never in the scrollback recorder."""
    columns, rows = os.get_terminal_size()
    if controls := renderer.render(url, ui.terminal, columns, rows):
        box.hide(clear=True)
        try:
            ui.terminal.write(controls)
        finally:
            box.refresh()


@after("extensions.agent.keep")
def kept(call: Call) -> None:
    """Pastes and attachments meet here, once, after the input or the tool results."""
    if call.exception or not isinstance(parts := call.args[0].get("content"), list):
        return
    if not ui.marked or not session.local():
        return
    for part in parts:
        if not isinstance(part, dict) or part.get("type") != "image_url":
            continue
        image = part.get("image_url")
        if isinstance(image, dict) and isinstance(url := image.get("url"), str):
            pending.append(url)
    flush()


@after("core.ui.write")
def flush(call: Call | None = None) -> None:
    """Wait for any grouped marks to be written, so a screenshot follows its tool."""
    if not pending or progress.marks:
        return
    urls = pending[:]
    pending.clear()
    if not box.on_terminal() or not sys.stdout.isatty():
        return
    for url in urls:
        try:
            preview(url)
        except Exception:
            # A failed preview must not abort the turn or suppress the next image.
            continue
