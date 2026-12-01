"""run.sh の Python の解決と、tts.py の再試行を検査する（ffmpeg・ネット・edge-tts 不要）。

tts.py は読み込むと音声合成が走るので import せず、関数 one だけを取り出して差し替え部品で動かす。
run.sh は一時フォルダに写し、記録するだけの偽 python / ffmpeg で最後まで流す。
"""

import ast
import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

SRC = Path(__file__).resolve().parents[1]
TOOL_DIR = Path(".")  # README で run.sh を呼ぶ場所から見た位置


def load_one(failures):
    """tts.py の one() を、最初の failures 回は失敗する synth につないで返す。"""
    tree = ast.parse((SRC / "tts.py").read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "one")
    calls = []

    async def synth(text, path, **kw):
        calls.append(kw)
        if len(calls) <= failures:
            raise ConnectionError("reset")
        return 1.0

    async def no_wait(_):
        return None

    ns = {
        "synth": synth,
        "socket": socket,
        "aiohttp": SimpleNamespace(TCPConnector=lambda family: ("connector", family)),
        "asyncio": SimpleNamespace(sleep=no_wait),
        "subprocess": SimpleNamespace(run=lambda *a, **k: None),
        "TAIL": 0.12,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "tts.py", "exec"), ns)
    return ns["one"], calls


def test_tts_first_try_uses_default_network():
    one, calls = load_one(failures=0)
    assert asyncio.run(one("a", "a.wav")) == pytest.approx(1.12)
    assert calls == [{}]


def test_tts_retries_over_ipv4():
    one, calls = load_one(failures=2)
    asyncio.run(one("a", "a.wav"))
    ipv4 = {"connector": ("connector", socket.AF_INET)}
    assert calls == [{}, ipv4, ipv4]


def test_tts_gives_up_after_four_tries():
    one, calls = load_one(failures=99)
    with pytest.raises(ConnectionError):
        asyncio.run(one("a", "a.wav"))
    assert len(calls) == 4


BASH = shutil.which("bash")
FAKE_PY = """#!/bin/sh
if [ "$1" = "-c" ]; then exec "$REAL_PY" "$@"; fi
echo "$1 utf8=$PYTHONUTF8" >> "$LOG"
case $1 in *render.py) : > subtitles.srt;; esac
"""


def script_file(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8", newline="\n")
    path.chmod(0o755)


@pytest.mark.skipif(not BASH or "system32" in BASH.lower(), reason="needs a POSIX bash")
@pytest.mark.parametrize("venv_python", [".venv/bin/python", ".venv/Scripts/python.exe"])
def test_run_sh_accepts_relative_python(tmp_path, venv_python):
    """README どおりの PYTHON=<相対パス>/.venv/bin/python で最後まで流れる（空白を含むフォルダでも）。"""
    root = tmp_path / "with space"
    tool = root / TOOL_DIR
    tool.mkdir(parents=True, exist_ok=True)
    shutil.copy(SRC / "run.sh", tool / "run.sh")
    (tool / "config.json").write_text(json.dumps({"out": "out/video.mp4", "script": "script.json"}), encoding="utf-8")
    (tool / "script.json").write_text("[]", encoding="utf-8")
    script_file(tool / venv_python, FAKE_PY)
    script_file(tmp_path / "fakebin" / "ffmpeg", "#!/bin/sh\nexit 0\n")
    log = tmp_path / "calls.log"
    env = {k: v for k, v in os.environ.items() if not k.startswith("RVG_") and k != "PYTHONUTF8"}
    env["PATH"] = str(tmp_path / "fakebin") + os.pathsep + env["PATH"]
    env["REAL_PY"] = Path(sys.executable).as_posix()
    env["LOG"] = log.as_posix()
    env["PYTHON"] = (TOOL_DIR / ".venv/bin/python").as_posix()
    done = subprocess.run(
        [BASH, (TOOL_DIR / "run.sh").as_posix()], cwd=root, env=env, capture_output=True, encoding="utf-8", errors="replace"
    )
    assert done.returncode == 0, done.stderr
    assert log.read_text(encoding="utf-8").split("\n")[:2] == ["../tts.py utf8=1", "../render.py utf8=1"]
