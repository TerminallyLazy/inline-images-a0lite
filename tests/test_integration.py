"""Run A0 Lite's real extension loader and conversation in a disposable home, offline."""

import asyncio
import base64
import io
import os
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from pathlib import Path
from unittest.mock import patch

try:
    from PIL import Image
except ImportError:
    Image = None

PLUGIN = Path(__file__).resolve().parents[1]
APP = Path(os.getenv("A0LITE_APP", Path.home() / ".a0lite/app")).resolve()
NAME = "terminallylazy/inline_images"


def setUpModule():
    global agent, box, chat, commands, llm, paste, progress, renderer, session, tools, ui
    enter = unittest.enterModuleContext
    home = Path(enter(tempfile.TemporaryDirectory()))
    enter(chdir(home))
    enter(patch.dict(os.environ, HOME=str(home), A0LITE_HOME=str(home)))
    os.environ.pop("A0LITE_SESSION", None)
    enter(patch.object(sys, "path", [str(APP / "a0lite"), *sys.path]))
    enter(patch.dict(sys.modules))
    folder = home / "config/.a0lite/plugins" / NAME
    folder.parent.mkdir(parents=True)
    folder.symlink_to(PLUGIN)
    from core import commands, config, extensions, plugins, ui
    assert plugins.found()[NAME].meta["name"] == NAME
    assert NAME not in {p.name for p in plugins.enabled()}
    config.save({"plugins": {NAME: True}, "verbosity": "preview"})
    extensions.load()
    from extensions import agent, chat, input as box, llm, paste, progress, session, tools
    from plugins.terminallylazy.inline_images import renderer


class Terminal(io.StringIO):
    def isatty(self):
        return True


class Conversation(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        enter = self.enterContext
        self.tty = enter(patch.object(ui, "terminal", Terminal()))
        enter(patch.object(ui, "marked", True))
        enter(patch.object(sys, "stdin", Terminal()))
        enter(patch.object(sys, "stdout", chat.Recorder(box.Screen(), "out")))
        enter(patch("os.get_terminal_size", return_value=os.terminal_size((80, 24))))
        self.draw = renderer.render
        self.render = enter(patch.object(renderer, "render", return_value="<preview>\r\n"))
        self.prompt = box.Box("draft", cursor=3)
        box.boxes[:] = [self.prompt]
        agent.attachments.clear()
        agent.messages.clear()
        paste.pastes.clear()
        chat.events.clear()
        chat.new()
        chat.save()

    async def test_live_turn(self):
        await self.check_turn("screenshot captured")

    async def test_compact_tools(self):
        with patch.object(progress, "mode", return_value="compact"):
            await self.check_turn("⬢")

    async def check_turn(self, step):
        first, second, shot = (paste.upload(data) for data in [b"paste", b"attached", b"screenshot"])
        marker = paste.mark(first)
        await commands.run(f"/image {second}")
        self.render.assert_not_called()  # still pending
        outputs = []

        async def screenshot(tool, arguments):
            await asyncio.create_task(session.receive({"command": f"image {shot}"}, outputs.append))
            return "screenshot captured"

        call = {"id": "1", "function": {"name": "terminal", "arguments": '{"command":"capture screen"}'}}
        replies = [{"role": "assistant", "content": "", "tool_calls": [call]},
                   {"role": "assistant", "content": "Finished."}]
        self.render.side_effect = [f"<frame{i}>\r\n" for i in range(3)]
        with patch.object(llm, "complete", side_effect=replies), patch.object(tools, "invoke", screenshot):
            await agent.turn(f"compare {marker} and {marker}")
        self.assertEqual(outputs, [{"output": f"Attached {shot}\n", "code": 0}])
        pictures = [paste.picture("image/png", path.read_bytes()) for path in (first, second, shot)]
        urls = [picture["image_url"]["url"] for picture in pictures]
        self.assertEqual([c.args for c in self.render.call_args_list], [(url, self.tty, 80, 24) for url in urls])
        shown = self.tty.getvalue()
        order = [shown.rindex(s) for s in ("<frame0>", "<frame1>", step, "<frame2>", "Finished.")]
        self.assertEqual(order, sorted(order))
        self.assertEqual((self.prompt.text, self.prompt.cursor), ("draft", 3))
        self.assertIn("draft", box.CODE.sub("", shown[order[-2]:]))
        messages = chat.lines(chat.folder() / "messages.jsonl")
        self.assertEqual(messages, agent.messages)
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "tool", "user", "assistant"])
        self.assertEqual([part for m in (messages[1], messages[4]) for part in m["content"] if part["type"] == "image_url"], pictures)
        self.assertEqual(messages[3]["content"], "screenshot captured")
        history = (chat.folder() / "scrollback.jsonl").read_text()
        self.assertNotIn("<frame", history)
        self.assertNotIn(";base64,", history)
        agent.restart(messages)
        chat.redraw()
        self.assertEqual(self.render.call_count, 3)

    @unittest.skipUnless(Image, "Install Pillow to test terminal pixels")
    async def test_real_preview_stays_out_of_text_and_history(self):
        image = io.BytesIO()
        Image.new("RGB", (24, 16), "green").save(image, "PNG")
        path = paste.upload(image.getvalue())
        self.render.side_effect = self.draw
        with patch.object(os, "environ", {"TERM_PROGRAM": "rex"}):
            await commands.run(f"/image {path}")
            self.assertNotIn("\x1b_G", self.tty.getvalue())
            with patch.object(llm, "complete", return_value={"role": "assistant", "content": "Green."}):
                await agent.turn("What color?")
        output = self.tty.getvalue()
        self.assertEqual(output.count("\x1b_G"), 1)
        payload = output.split("\x1b_G", 1)[1].split(";", 1)[1].split("\x1b\\", 1)[0]
        with Image.open(io.BytesIO(base64.b64decode(payload, validate=True))) as frame:
            self.assertEqual(frame.getpixel((0, 0)), (0, 128, 0, 255))
        self.assertLess(output.index(payload), output.index("Green."))
        self.assertNotIn("data:image/", output)
        self.assertNotIn(payload, (chat.folder() / "scrollback.jsonl").read_text())

    async def test_redirected_or_not_a_local_session(self):
        message = {"role": "user", "content": [paste.picture("image/png", b"test")]}
        with redirect_stdout(io.StringIO()) as pipe:
            agent.keep(message)
        self.assertEqual(pipe.getvalue(), "")
        with patch.object(ui, "marked", False):
            agent.keep(message)
        with patch.object(session, "local", return_value=False):
            agent.keep(message)
        self.render.assert_not_called()

    async def test_bad_part_and_failed_preview_do_not_break_next_image(self):
        image = paste.picture("image/png", b"test")
        self.render.side_effect = [None, OSError("terminal"), "<preview>\r\n"]
        message = {"role": "user", "content": [{"type": "image_url", "image_url": None}, image, image, image]}
        agent.keep(message)
        self.assertEqual(self.tty.getvalue().count("<preview>"), 1)
        self.assertEqual(agent.messages, [message])
