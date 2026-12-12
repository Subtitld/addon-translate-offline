#!/usr/bin/env python3
"""Offline translation add-on for Subtitld (task: ``translate.text``).

Speaks Subtitld's JSON-line add-on protocol on stdin/stdout. Translation runs
fully offline with **CTranslate2 + SentencePiece** — no cloud, no API key, no
rate limits. Per-language-pair NMT models (the OPUS-MT models Argos Translate
distributes) are downloaded once on first use and cached locally; after that
everything is local and torch-free (CTranslate2 is a standalone C++ engine).

Wire protocol (one JSON object per line):
  add-on -> host : {"type":"hello","protocol":1,"addon":..,"version":..,"capabilities":[..]}
  host -> add-on : {"type":"ready",..}
  host -> add-on : {"id":..,"type":"translate.text","params":{"text","source","target","options"}}
  add-on -> host : {"id":..,"type":"result","data":{"text": "<translated>"}}
  add-on -> host : {"id":..,"type":"error","code":..,"message":..}
  host -> add-on : {"type":"shutdown"}

stderr is free-form logging; stdout carries only protocol frames.

The manifest lists no "features", so Subtitld sends no `glossary` or
`context` params; any it sent would be ignored here.
"""

import io
import json
import os
import sys
import zipfile
import urllib.request

ADDON_ID = 'translate-offline'
ADDON_VERSION = '26.11.1'
PROTOCOL_VERSION = 1

# Argos package index — a static JSON listing every downloadable model with its
# (from_code, to_code) and a download link to the .argosmodel (a zip holding a
# CTranslate2 model + a sentencepiece model). We read it once to resolve a URL.
ARGOS_INDEX_URL = 'https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json'

# The model host (argos-net.com) 403s the default urllib User-Agent, so send a
# browser-like one on every request.
_USER_AGENT = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Subtitld-Addon'


def _http_get(url, timeout):
    req = urllib.request.Request(url, headers={'User-Agent': _USER_AGENT})
    return urllib.request.urlopen(req, timeout=timeout)


def log(*args):
    print('[translate-offline]', *args, file=sys.stderr, flush=True)


def send(frame):
    sys.stdout.write(json.dumps(frame, ensure_ascii=False, separators=(',', ':')) + '\n')
    sys.stdout.flush()


def _cache_dir():
    root = os.environ.get('SUBTITLD_ADDON_CACHE') or os.path.join(
        os.path.expanduser('~'), '.cache', 'subtitld', 'translate-offline')
    os.makedirs(root, exist_ok=True)
    return root


def _norm(code, default):
    """App code ('en-us', 'pt-BR') -> 2-letter Argos code ('en', 'pt')."""
    if not code:
        return default
    return str(code).strip().lower().split('-')[0].split('_')[0] or default


class _Engine:
    """Lazily loads and caches per-pair CTranslate2 translators."""

    def __init__(self):
        self._index = None
        self._models = {}  # (src, tgt) -> (ctranslate2.Translator, sentencepiece proc)

    def _load_index(self):
        if self._index is None:
            with _http_get(ARGOS_INDEX_URL, timeout=30) as resp:
                self._index = json.loads(resp.read().decode('utf-8'))
        return self._index

    def _model_url(self, src, tgt):
        for pkg in self._load_index():
            if pkg.get('from_code') == src and pkg.get('to_code') == tgt:
                links = pkg.get('links') or []
                if links:
                    return links[0]
        return None

    def _ensure_model_dir(self, src, tgt):
        """Return a local dir containing the extracted CTranslate2 model +
        sentencepiece model for src->tgt, downloading it once if needed."""
        pair_dir = os.path.join(_cache_dir(), f'{src}_{tgt}')
        # Argos packages extract into a subfolder; we normalise by extracting
        # flat and locating model/ + sentencepiece.model.
        marker = os.path.join(pair_dir, '.ready')
        if not os.path.exists(marker):
            url = self._model_url(src, tgt)
            if not url:
                raise LookupError(f'no offline model for {src}->{tgt}')
            log(f'downloading model {src}->{tgt} from {url}')
            with _http_get(url, timeout=120) as resp:
                blob = resp.read()
            os.makedirs(pair_dir, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(blob)) as zf:
                zf.extractall(pair_dir)
            open(marker, 'w').close()
        return pair_dir

    @staticmethod
    def _find(pair_dir):
        ct2_dir = None
        sp_path = None
        for root, _dirs, files in os.walk(pair_dir):
            if 'model.bin' in files:
                ct2_dir = root
            for f in files:
                if f.endswith('.spm') or f == 'sentencepiece.model' or f.endswith('sp_model.model'):
                    sp_path = os.path.join(root, f)
        return ct2_dir, sp_path

    def translate(self, text, src, tgt, beam_size=2):
        import ctranslate2
        import sentencepiece
        key = (src, tgt)
        if key not in self._models:
            pair_dir = self._ensure_model_dir(src, tgt)
            ct2_dir, sp_path = self._find(pair_dir)
            if not ct2_dir or not sp_path:
                raise LookupError(f'model files missing for {src}->{tgt}')
            translator = ctranslate2.Translator(ct2_dir, device='cpu', inter_threads=1)
            sp = sentencepiece.SentencePieceProcessor(model_file=sp_path)
            self._models[key] = (translator, sp)
        translator, sp = self._models[key]
        tokens = sp.encode(text, out_type=str)
        beam_size = max(1, min(5, int(beam_size or 2)))
        result = translator.translate_batch([tokens], beam_size=beam_size, max_batch_size=1)
        pieces = result[0].hypotheses[0]
        # Detokenize SentencePiece pieces: join and turn the ▁ word-boundary
        # marker (U+2581) back into spaces. (sp.decode on raw pieces from CT2
        # doesn't reliably strip the marker, so do it explicitly.)
        return ''.join(pieces).replace('▁', ' ').strip()


def main():
    send({
        'type': 'hello',
        'protocol': PROTOCOL_VERSION,
        'addon': ADDON_ID,
        'version': ADDON_VERSION,
        'capabilities': [{'task': 'translate.text'}],
    })

    engine = _Engine()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            frame = json.loads(line)
        except json.JSONDecodeError:
            continue
        ftype = frame.get('type')

        if ftype == 'ready':
            log('handshake complete')
            continue
        if ftype == 'shutdown':
            log('shutdown requested')
            break
        if ftype == 'cancel':
            continue  # translations are short; nothing to abort

        if ftype == 'translate.text':
            req_id = frame.get('id')
            params = frame.get('params') or {}
            text = (params.get('text') or '').strip()
            src = _norm(params.get('source'), 'en')
            tgt = _norm(params.get('target'), 'en')
            if not text:
                send({'id': req_id, 'type': 'result', 'data': {'text': ''}})
                continue
            if src == tgt:
                send({'id': req_id, 'type': 'result', 'data': {'text': text}})
                continue
            options = params.get('options') or {}
            try:
                translated = engine.translate(text, src, tgt, beam_size=options.get('beam_size', 2))
                send({'id': req_id, 'type': 'result', 'data': {'text': translated}})
            except LookupError as exc:
                send({'id': req_id, 'type': 'error',
                      'code': 'unsupported_language', 'message': str(exc)})
            except (urllib.error.URLError, TimeoutError) as exc:
                send({'id': req_id, 'type': 'error',
                      'code': 'network_unavailable',
                      'message': f'model download failed: {exc}'})
            except Exception as exc:  # noqa: BLE001
                send({'id': req_id, 'type': 'error',
                      'code': 'internal', 'message': repr(exc)})
            continue

    log('exiting')


if __name__ == '__main__':
    main()
