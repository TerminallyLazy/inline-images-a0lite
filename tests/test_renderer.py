"""Exercise terminal protocols in memory; never write graphics to the test runner."""

import base64
import os
import random
import re
import struct
import sys
import unittest
from io import BytesIO, StringIO
from unittest.mock import patch

import renderer

try:
    from PIL import Image, PngImagePlugin
except ImportError:
    Image = None


class Terminal(StringIO):
    def isatty(self):
        return True


def url(raw, kind="PNG"):
    return f"data:image/{kind.lower()};base64," + base64.b64encode(raw).decode("ascii")


def encoded(image, kind="PNG", **options):
    output = BytesIO()
    image.save(output, kind, **options)
    return output.getvalue()


class CapabilityTests(unittest.TestCase):
    def test_unsupported_displays_skip_decode(self):
        for env in (
            {}, {"TERM": "xterm-256color"}, {"TERM_PROGRAM": "Apple_Terminal"},
            {"TERM": "dumb", "TERM_PROGRAM": "Rex"}, {"TERM_PROGRAM": "tmux", "TERM": "xterm-kitty"},
            {"TERM": "screen-256color", "TERM_PROGRAM": "iTerm.app"},
            {"TMUX": "yes", "TERM_PROGRAM": "Ghostty"}, {"STY": "yes", "TERM_PROGRAM": "kitty"},
            {"ZELLIJ": "yes", "TERM_PROGRAM": "WezTerm"},
        ):
            with self.subTest(env=env), patch.object(os, "environ", env), patch.object(renderer, "_preview") as decode:
                self.assertIsNone(renderer.render("data:image/png;base64,AA==", Terminal(), 80, 24))
                decode.assert_not_called()

    def test_redirected_closed_and_tiny_terminals(self):
        closed = StringIO()
        closed.close()
        with patch.object(os, "environ", {"TERM": "xterm-kitty"}), patch.object(renderer, "_preview") as decode:
            for stream, columns, rows in [(StringIO(), 80, 24), (closed, 80, 24), (Terminal(), 3, 40), (Terminal(), 80, 3)]:
                self.assertIsNone(renderer.render("data:image/png;base64,AA==", stream, columns, rows))
            decode.assert_not_called()

    def test_oversized_input_never_reaches_decoder(self):
        with patch.object(os, "environ", {"TERM": "xterm-kitty"}), patch.object(renderer, "MAX_BYTES", 12):
            with patch.object(base64, "b64decode") as decode:
                self.assertIsNone(renderer.render(url(b"x" * 13), Terminal(), 80, 24))
                decode.assert_not_called()

    def test_tty_reports_cell_size(self):
        with patch("fcntl.ioctl", return_value=struct.pack("HHHH", 24, 80, 800, 480)):
            with patch.object(Terminal, "fileno", return_value=1):
                self.assertEqual(renderer._cell_size(Terminal()), (10, 20))
        self.assertEqual(renderer._cell_size(Terminal()), (8, 16))


@unittest.skipUnless(Image, "Install Pillow to exercise raster decoding and graphics output")
class RenderTests(unittest.TestCase):
    def draw(self, data, columns=80, rows=24, **env):
        tty = Terminal()
        with patch.object(os, "environ", env or {"TERM_PROGRAM": "Rex"}):
            result = renderer.render(data, tty, columns, rows)
        self.assertFalse(tty.getvalue())  # the caller owns all terminal writes
        return result

    def unpack_kitty(self, display, cols, lines):
        self.assertTrue(display.startswith("\r\n" * lines + f"\x1b7\x1b[{lines}A\x1b[C"))
        self.assertTrue(display.endswith("\x1b8"))
        chunks = re.findall(r"\x1b_G([^;]+);([A-Za-z0-9+/=]+)\x1b\\", display)
        self.assertTrue(chunks)
        for index, (command, payload) in enumerate(chunks):
            more = index + 1 < len(chunks)
            first = f"a=T,t=d,f=100,c={cols},r={lines},C=1," if not index else ""
            self.assertEqual(command, first + f"m={int(more)},q=2")
            self.assertLessEqual(len(payload), 4096)
            if more:
                self.assertEqual(len(payload), 4096)
        raw = base64.b64decode("".join(part for _, part in chunks), validate=True)
        return Image.open(BytesIO(raw), formats=["PNG"])

    def test_kitty_terminals_and_supported_formats(self):
        image = Image.new("RGB", (10, 20), "red")
        for kind in ("PNG", "JPEG", "GIF", "WEBP"):
            data = url(encoded(image, kind), kind)
            for env in ({"TERM_PROGRAM": "Rex"}, {"TERM_PROGRAM": "WezTerm"}, {"TERM": "xterm-ghostty"}, {"TERM": "xterm-kitty"}):
                with self.subTest(kind=kind, env=env):
                    result = self.unpack_kitty(self.draw(data, **env), 2, 2)
                    self.assertEqual(result.getbbox(), (0, 0, 10, 20))
                    self.assertEqual(result.size, (16, 32))

    def test_large_payload_chunking_and_iterm_cursor(self):
        pixels = random.Random(9).randbytes(640 * 288 * 4)
        image = Image.frombytes("RGBA", (640, 288), pixels)
        data = url(encoded(image))
        display = self.draw(data, 200, 100)
        self.assertGreater(display.count("\x1b_G"), 1)
        self.assertTrue(self.unpack_kitty(display, 80, 18).tobytes() == pixels)
        iterm = self.draw(data, 200, 100, TERM_PROGRAM="iTerm.app")
        self.assertLess(len(iterm), 1024 * 1024)
        self.assertTrue(iterm.startswith("\r\n" * 18 + "\x1b7\x1b[18A\x1b[C\x1b]1337;File=inline=1;width=80;height=18;preserveAspectRatio=1:"))
        self.assertTrue(iterm.endswith("\x07\x1b8"))
        image = Image.open(BytesIO(base64.b64decode(iterm.partition(":")[2][:-3], validate=True)))
        self.assertTrue(image.tobytes() == pixels)

    def test_aspect_ratio_and_padding(self):
        for size, terminal, cells, visible in [
            ((1600, 800), (80, 24), (48, 12), (384, 192)),
            ((800, 1600), (80, 24), (12, 12), (96, 192)),
            ((1600, 800), (11, 8), (9, 3), (72, 36)),
            ((1600, 800), (4, 4), (2, 1), (16, 8)),
        ]:
            with self.subTest(size=size, terminal=terminal):
                data = url(encoded(Image.new("RGB", size, "blue")))
                preview = self.unpack_kitty(self.draw(data, *terminal), *cells)
                self.assertEqual(preview.getbbox(), (0, 0, *visible))

    def test_orientation_and_metadata_removal(self):
        image = Image.new("RGB", (128, 64), "blue")
        exif = Image.Exif()
        exif[274] = 6
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "Not terminal data\x1b]52;!")
        data = url(encoded(image, pnginfo=info, exif=exif))
        preview = self.unpack_kitty(self.draw(data), 8, 8)
        self.assertEqual(preview.getbbox(), (0, 0, 64, 128))
        self.assertFalse(preview.info)

    def test_invalid_mismatched_or_incomplete(self):
        image = Image.new("RGB", (32, 16), "red")
        for data in [None, "", "file:///sample.png", "https://example.org/image", "data:image/png;base64,!!\x1b",
                     url(b"not pixels"), url(encoded(image), "JPEG"), url(encoded(image)) + "\x1b]52;"]:
            self.assertIsNone(self.draw(data))
        for kind in ("PNG", "GIF", "WEBP", "JPEG"):
            raw = encoded(image, kind)
            self.assertIsNone(self.draw(url(raw[:-1], kind)))
            self.assertIsNone(self.draw(url(raw[:len(raw) // 2], kind)))

    def test_missing_pillow_and_large_dimensions(self):
        data = url(encoded(Image.new("RGB", (16, 16))))
        with patch.dict(sys.modules, {"PIL": None}):
            self.assertIsNone(self.draw(data))
        with patch.object(renderer, "MAX_PIXELS", 255), patch.object(Image.Image, "load") as load:
            self.assertIsNone(self.draw(data))
            load.assert_not_called()
        self.assertIsNone(self.draw(url(encoded(Image.new("RGB", (1, renderer.MAX_EDGE + 1))))))
