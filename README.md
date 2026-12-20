# Inline Images for A0 Lite

[![A0 Lite Plugin](https://api.agent-zero.ai/lite/plugins/badge.svg?repo=terminallylazy/inline-images-a0lite)](https://www.agent-zero.ai/p/lite/plugins/?repo=terminallylazy/inline-images-a0lite)

See the screenshot your agent just inspected, right above the next reply. Pasted images and `/image` attachments appear in the same conversation, without switching to a viewer.

## Install and enable

Requires A0 Lite 0.16 or newer (before 1.0) and a [supported terminal](#what-displays). Review the code first: plugins run with your permissions. The installer uses `uv` to add Pillow 10.3 or newer to A0 Lite’s Python environment, even while the plugin is off.

Run these commands **one at a time** in A0 Lite. Installation uses the GitHub repository name. The plugin is **off by default**; enable it by its shorter plugin ID.

```text
/plugins install terminallylazy/inline-images-a0lite
/plugins on terminallylazy/inline_images
```

Use `/plugins list` to confirm it is on. Run `/reload` if the session did not restart automatically. To turn it off, run `/plugins off terminallylazy/inline_images`. Disabling does not uninstall Pillow.

## Try it

- Paste a clipboard image into the composer (Ctrl+V) and send the message. A repeated marker in one input produces one preview, as A0 Lite sends one image part.
- Run `/image /absolute/path/to/photo.jpg` with A0 Lite's bundled image plugin enabled. **Send the next message** to see the pending image with that input.
- Ask the agent to inspect a screenshot with `$A0LITE image /absolute/path/to/screen.png`. When the command runs during a tool step, the preview follows the tool results, before the next answer. In compact mode it waits for the grouped tool marks. Multiple images follow their message order.

## What displays

| Terminal | Preview |
| --- | --- |
| Rex, kitty, Ghostty, WezTerm | Kitty graphics protocol |
| iTerm2 | Inline images (OSC 1337) |
| Unknown terminals, multiplexers, non-interactive or redirected output | Normal A0 Lite text only |

Detection uses terminal hints, not interactive probes. Use a direct terminal with graphics enabled. PNG, JPEG, GIF and WebP display as a static first frame. The renderer applies orientation, strips metadata and fits the image proportionally within 80 × 18 cells, half the terminal height and 640 × 288 pixels. Cell dimensions are estimated when unavailable.

Invalid images, missing Pillow, terminals narrower or shorter than four cells, and files over 12 MiB, 16,777,216 pixels or 16,384 pixels per edge keep the normal text. These limits affect **previews only**. A0 Lite's own chat files and provider requests still contain the original attachments. The terminal receives the preview pixels; consider who can see or record it.

Previews are live, not saved terminal commands. `/redraw`, a full redraw on resize, or resuming a chat restores A0 Lite's text, not the graphics. Scrolling behavior depends on the terminal. Text-only screenshots, Markdown links and image paths by themselves do not create previews.

## Troubleshooting

If you only see text, check `/plugins list`, use a direct terminal without a multiplexer, and send a message after attaching the file. The plugin previews images already attached to the conversation. It does not take screenshots, open paths from messages, fetch links, or change what the model sees.

If an A0 Lite update replaced its Python environment, restore Pillow by running the installed `install.py` with A0 Lite’s Python and `uv` on `PATH`. For the standard installation:

```sh
PATH="$HOME/.a0lite/bin:$PATH" "$HOME/.a0lite/app/.venv/bin/python" \
  "$HOME/.a0lite/config/.a0lite/plugins/terminallylazy/inline_images/install.py"
```

Then run `/reload`. No packages are installed on plugin startup.

## Test

From a checkout, use Python 3.12+ with Pillow and an A0 Lite installation:

```sh
A0LITE_APP="$HOME/.a0lite/app" python3 -B -m unittest discover -s tests -v
```

`A0LITE_APP` can instead point at an A0 Lite checkout (the parent of `a0lite/`). Integration tests use temporary homes, a simulated terminal, a stubbed model and real A0 Lite conversation hooks. No API keys, network requests or running session are needed.

## References

- A0 Lite [plugin layout and lifecycle](https://github.com/agent0ai/a0lite/blob/main/a0lite/plugins/AGENTS.md), [extension hooks](https://github.com/agent0ai/a0lite/blob/main/a0lite/extensions/AGENTS.md) and [terminal output contract](https://github.com/agent0ai/a0lite/blob/main/a0lite/core/AGENTS.md).
- [a0-connector PR #21](https://github.com/agent0ai/a0-connector/pull/21): image entries, bounded sizing and renderer selection.
- OpenAI Codex: [transcript previews](https://github.com/openai/codex/blob/07dbaa63b2fbff7a0e8540b8ac07541613435d9f/codex-rs/tui/src/transcript_image.rs), [terminal detection](https://github.com/openai/codex/blob/07dbaa63b2fbff7a0e8540b8ac07541613435d9f/codex-rs/tui/src/terminal_capabilities/images.rs) and [cell sizing](https://github.com/openai/codex/blob/07dbaa63b2fbff7a0e8540b8ac07541613435d9f/codex-rs/tui/src/tui/image_cells.rs).
