"""Protocol smoke test — spawns the add-on and drives the JSON-line loop.

Covers the handshake, the same-language fast path, and empty input. None of
these download a model, so the test runs offline in CI (a real-translation
test would need the ~60 MB model download and is left to manual runs).
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _spawn():
    return subprocess.Popen(
        [sys.executable, '-m', 'translate_offline'],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1,
        cwd=str(ROOT),
    )


def _send(proc, frame):
    proc.stdin.write(json.dumps(frame) + '\n')
    proc.stdin.flush()


def _recv(proc):
    return json.loads(proc.stdout.readline())


def test_protocol_loop():
    proc = _spawn()
    try:
        hello = _recv(proc)
        assert hello['type'] == 'hello'
        assert hello['addon'] == 'translate-offline'
        assert any(c.get('task') == 'translate.text' for c in hello['capabilities'])

        _send(proc, {'type': 'ready', 'protocol': 1})

        # Same-language request echoes the text (no model needed).
        _send(proc, {'id': 'a', 'type': 'translate.text',
                     'params': {'text': 'Bom dia', 'source': 'pt-BR', 'target': 'pt-PT'}})
        r = _recv(proc)
        assert r['id'] == 'a' and r['type'] == 'result'
        assert r['data']['text'] == 'Bom dia'

        # Empty text -> empty result.
        _send(proc, {'id': 'b', 'type': 'translate.text',
                     'params': {'text': '   ', 'source': 'en', 'target': 'pt'}})
        r = _recv(proc)
        assert r['id'] == 'b' and r['data']['text'] == ''

        _send(proc, {'type': 'shutdown'})
        proc.stdin.close()
        assert proc.wait(timeout=5) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
