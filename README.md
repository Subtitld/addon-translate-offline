# Offline Translate add-on for Subtitld

Fully **offline** subtitle translation for [Subtitld](https://github.com/Subtitld/subtitld).
No cloud, no API key, **no rate limits**.

- Serves the `translate.text` task over Subtitld's add-on protocol.
- Backed by **[CTranslate2](https://github.com/OpenNMT/CTranslate2) + SentencePiece** — a
  lightweight, CPU-only, **torch-free** inference stack.
- Uses small **per-language-pair NMT models** (the OPUS-MT models distributed by
  Argos Translate). Each pair's model (~60–80 MB) downloads once on first use and
  is cached under `~/.cache/subtitld/translate-offline/`; after that everything
  runs locally.

## Usage

Install it from Subtitld's **Add-ons** dialog, then pick **Offline Translate** in the
Translation panel's engine dropdown. The source language is the subtitle language set
in the Import panel (default en-US); the target is your chosen language.

First translation of a new language pair downloads its model (needs network once);
subsequent translations are fully offline and fast (~0.3 s/line on CPU).

### Glossary terms and context

Subtitld can tell an engine the project's glossary terms in each line and the
subtitles around it (the `glossary` and `context` params of `translate.text`),
but only when the engine's manifest lists them in `"features"`. These OPUS-MT
models translate one sentence at a time and cannot be steered, so this add-on
does not list them and is sent the line alone. Subtitld still uses the
translation memory's exact matches before asking it.

## Supported languages

Any pair for which an OPUS/Argos model exists (English, Portuguese, Spanish, French,
German, Italian, Dutch, Russian, Ukrainian, Polish, Turkish, Arabic, Chinese,
Japanese, Korean, Hindi, and more). Unsupported pairs return a clear
`unsupported_language` error.

## Development

```bash
pip install -e '.[dev]'
python -m translate_offline          # runs the add-on (speaks the protocol on stdio)
pytest                               # protocol smoke tests (no model download)
```

Build a self-contained bundle:

```bash
pip install -e '.[build]'
pyinstaller pyinstaller.spec --noconfirm   # -> dist/translate-offline-addon/
```

Releases are built for linux/macOS/Windows by the `Release` GitHub Action on a `v*`
tag and published to the Subtitld add-ons catalog.

## License

MIT (this add-on). The downloaded models carry their own licenses (OPUS-MT / Argos,
typically MIT/CC).
