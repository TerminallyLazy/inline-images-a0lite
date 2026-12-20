# Inline Images DOX

## Purpose

Standalone, opt-in A0 Lite plugin for live terminal previews. Follow A0 Lite's [plugin](https://github.com/agent0ai/a0lite/blob/main/a0lite/plugins/AGENTS.md) and [extension](https://github.com/agent0ai/a0lite/blob/main/a0lite/extensions/AGENTS.md) contracts. No core edits.

## Ownership

- `plugin.json` defines `terminallylazy/inline_images`, disabled by default. `install.py` provisions Pillow with the host interpreter, never on import.
- `extensions/inline_images.py` owns conversation timing and input-box handling. `renderer.py` owns capability checks, image validation, sizing and protocol encoding.
- `README.md` owns setup, support and limitations. Keep the root Plugin Hub badge pointed at `terminallylazy/inline-images-a0lite` (GitHub), not the plugin ID. Choose at most three [Hub category IDs](https://www.agent-zero.ai/src/lib/liteCategories.json) in `plugin.json`.
- `tests/` covers hooks and rendering. `.github/workflows/test.yml` runs the installer and suite against the A0 Lite 0.16.0 distribution on Python 3.12 and 3.15.

## Local contracts

- Observe successful `extensions.agent.keep` calls only. Pasted images and `/image` attachments converge there in conversation order. In compact mode defer previews until `core.ui.write` has committed the grouped tool marks.
- `renderer.render(data_url, stream, columns, rows)` returns controls ending below the preview at column one, or `None` for normal text. No probing, path reads from messages, network fetches or changes to messages, prompts or logs.
- Hide the active box only for actual graphics; write controls to `core.ui.terminal`, then refresh the box. Never send graphics through `ui.write`, command replies or captured output.

## Verification

Run `A0LITE_APP=/path/to/a0lite-checkout python3 -B -m unittest discover -s tests -v` with Pillow. Use temporary `HOME` and `A0LITE_HOME` and unset `A0LITE_SESSION` for manual checks. Never test against live config or chats. For placement changes, check the input box and following text in a supported terminal; report simulated checks separately.
