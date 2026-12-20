"""Terminal-only image previews. Never probe stdin or send source bytes to the terminal."""

import base64
import os
import struct
import warnings
from io import BytesIO
from typing import TextIO

FORMATS = {f"data:image/{kind.lower()};base64": kind for kind in ("PNG", "JPEG", "GIF", "WEBP")}
MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 16 * 1024 * 1024
MAX_EDGE = 16384


def _protocol(stream: TextIO) -> str | None:
    try:
        if not stream.isatty():
            return None
    except (AttributeError, OSError, ValueError):
        return None
    env = os.environ
    term = env.get("TERM", "").lower()
    program = env.get("TERM_PROGRAM", "").lower()
    if term in ("dumb", "linux") or term.startswith(("screen", "tmux")):
        return None
    if any(env.get(name) for name in ("TMUX", "STY", "ZELLIJ", "ZELLIJ_SESSION_NAME")):
        return None
    if program in ("iterm.app", "iterm2"):
        return "iterm"
    if program:
        return "kitty" if program in ("kitty", "ghostty", "wezterm", "rex") else None
    if term in ("xterm-kitty", "xterm-ghostty", "wezterm", "xterm-rex") or env.get("KITTY_WINDOW_ID"):
        return "kitty"
    return None


def _cell_size(stream: TextIO) -> tuple[int, int]:
    """Some PTYs report zero pixel dimensions. Use a conventional 1:2 cell then."""
    try:
        import fcntl
        import termios

        size = fcntl.ioctl(stream.fileno(), termios.TIOCGWINSZ, bytes(8))
        rows, cols, width, height = struct.unpack("HHHH", size)
        if rows and cols and 0 < width // cols <= 64 and 0 < height // rows <= 128:
            return width // cols, height // rows
    except (ImportError, AttributeError, OSError, TypeError, ValueError):
        pass
    return 8, 16


def _preview(url: str, columns: int, rows: int, cell: tuple[int, int]) -> tuple[str, int, int] | None:
    if not isinstance(url, str) or len(url) > 32 + 4 * (MAX_BYTES // 3):
        return None
    header, _, encoded = url.partition(",")
    kind = FORMATS.get(header)
    if not kind or not encoded or len(encoded) > 4 * (MAX_BYTES // 3):
        return None

    # Bound the raster as well as the placement. Even incompressible RGBA fits iTerm's 1 MiB OSC limit.
    cw, ch = cell
    bounds = min(80, columns - 2, 640 // cw) * cw, min(18, rows // 2, 288 // ch) * ch
    try:
        from PIL import Image, ImageOps

        raw = base64.b64decode(encoded, validate=True)
        # Pillow can render the first frame even with a missing PNG checksum or GIF trailer.
        if kind == "PNG" and not raw.endswith(b"\x00\x00\x00\x00IEND\xaeB`\x82"):
            return None
        if kind == "GIF" and not raw.endswith(b"\x00;"):
            return None
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with Image.open(BytesIO(raw), formats=[kind]) as source:
                if max(source.size) > MAX_EDGE or source.width * source.height > MAX_PIXELS:
                    return None
                source.verify()
            with Image.open(BytesIO(raw), formats=[kind]) as source:
                ImageOps.exif_transpose(source, in_place=True)
                source.thumbnail(bounds, Image.Resampling.LANCZOS)
                cols, lines = -(-source.width // cw), -(-source.height // ch)
                # Kitty stretches to whole cells. Pad the last partial cells, retaining only pixels.
                canvas = Image.new("RGBA", (cols * cw, lines * ch))
                canvas.paste(source.convert("RGBA"))
                png = BytesIO()
                canvas.save(png, format="PNG")
    except Exception:  # Missing decoder or invalid input: never disrupt conversation output.
        return None
    return base64.b64encode(png.getvalue()).decode("ascii"), cols, lines


def _kitty(payload: str, cols: int, lines: int) -> str:
    parts = []
    for start in range(0, len(payload), 4096):
        placement = "" if start else f"a=T,t=d,f=100,c={cols},r={lines},C=1,"
        more = int(start + 4096 < len(payload))
        parts.append(f"\x1b_G{placement}m={more},q=2;{payload[start:start + 4096]}\x1b\\")
    return "".join(parts)


def render(data_url: str, stream: TextIO, columns: int, rows: int) -> str | None:
    """Return control codes for the real terminal, or None to keep just A0 Lite's text."""
    if columns < 4 or rows < 4 or not (protocol := _protocol(stream)):
        return None
    if not (preview := _preview(data_url, columns, rows, _cell_size(stream))):
        return None
    payload, cols, lines = preview
    if protocol == "kitty":
        image = _kitty(payload, cols, lines)
    else:
        image = f"\x1b]1337;File=inline=1;width={cols};height={lines};preserveAspectRatio=1:{payload}\x07"
    # Scroll the rows into existence first. Save and restore *below* them at column one,
    # so neither protocol's cursor behavior can overwrite the following input box.
    return "\r\n" * lines + f"\x1b7\x1b[{lines}A\x1b[C{image}\x1b8"
