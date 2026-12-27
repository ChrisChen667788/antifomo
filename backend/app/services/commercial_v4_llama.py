"""Read an operator-owned, already-running loopback llama-server. Never launch a model.

Host paths, PID and digests come only from the deployment environment. A self-reported
model name is insufficient. The connected socket, executable, argv and mapped GGUF
must all belong to the pinned process before a single byte of the request is sent.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic

from app.services import commercial_local_inference as local
from app.services.commercial_runtime import digest

PREFIX = "COMMERCIAL_LLAMA_CPP_"
HOST = "127.0.0.1"
PORT = 18080
ALIAS = "antifomo-local"
NAME = "llama.cpp"


@dataclass(frozen=True)
class Pins:
    pid: int
    binary: Path
    weights: Path
    binary_sha: str
    weights_sha: str

    @property
    def argv(self):
        return [
            str(self.binary),
            "--model",
            str(self.weights),
            "--alias",
            ALIAS,
            "--host",
            HOST,
            "--port",
            str(PORT),
            "--ctx-size",
            str(local._CONTEXT),
            "--parallel",
            "1",
        ]


def configured():
    """Only accept exact server parameters. No user-supplied URI, token or extra arguments."""
    if os.environ.get(PREFIX + "ENABLED") != "1" or sys.platform not in (
        "linux",
        "darwin",
    ):
        return None
    options = {
        k[len(PREFIX) :]: v for k, v in os.environ.items() if k.startswith(PREFIX)
    }
    if set(options) != {
        "ENABLED",
        "PID",
        "BINARY",
        "MODEL",
        "BINARY_SHA256",
        "MODEL_SHA256",
    }:
        return None
    if not re.fullmatch(r"[1-9]\d{0,8}", options["PID"]):
        return None
    if not all(
        re.fullmatch(r"[0-9a-f]{64}", options[k])
        for k in ("BINARY_SHA256", "MODEL_SHA256")
    ):
        return None
    paths = []
    for k in ("BINARY", "MODEL"):
        value = options[k]
        if (
            not re.fullmatch(r"/[a-zA-Z0-9._+/-]{1,480}", value)
            or ".." in Path(value).parts
            or "//" in value
        ):
            return None
        paths.append(Path(value))
    if paths[0].name != "llama-server" or paths[1].suffix.lower() != ".gguf":
        return None
    return Pins(
        int(options["PID"]), *paths, options["BINARY_SHA256"], options["MODEL_SHA256"]
    )


def _guard(condition):
    if not condition:
        raise local.Unavailable("not_verified")


def _stamp(path):
    value = path.stat(follow_symlinks=False)
    _guard(
        stat.S_ISREG(value.st_mode)
        and value.st_size > 0
        and not (value.st_mode & 0o022)
        and value.st_uid in {0, os.getuid()}
        and path.resolve(strict=True) == path
    )
    return (
        value.st_dev,
        value.st_ino,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
    )


@lru_cache(maxsize=4)
def _check_file(path, stamp, expected, model):
    with path.open("rb") as file:
        meta = os.fstat(file.fileno())
        _guard((meta.st_dev, meta.st_ino, meta.st_size) == stamp[:3])
        if model:
            _guard(file.read(4) == b"GGUF")
            file.seek(0)
        _guard(hashlib.file_digest(file, "sha256").hexdigest() == expected)
        _guard(stamp == _stamp(path))
    return True


def _linux(pins, client_port):
    proc = Path("/proc") / str(pins.pid)
    _guard(proc.stat().st_uid == os.getuid() and (proc / "exe").samefile(pins.binary))
    _guard(
        (proc / "cmdline").read_bytes().decode().rstrip("\0").split("\0") == pins.argv
    )
    with (proc / "maps").open() as rows:
        mapped = [row.split(maxsplit=5) for row in rows if ".gguf" in row.lower()]
    weights = pins.weights.stat()
    _guard(
        mapped
        and all(
            len(parts) == 6
            and parts[5].strip() == str(pins.weights)
            and int(parts[4]) == weights.st_ino
            and tuple(int(i, 16) for i in parts[3].split(":"))
            == (os.major(weights.st_dev), os.minor(weights.st_dev))
            for parts in mapped
        )
    )
    if client_port is None:
        return
    local_end = f"0100007F:{PORT:04X}"
    remote = f"0100007F:{client_port:04X}"
    with (proc / "net/tcp").open() as lines:
        sockets = {
            line[9]
            for row in lines
            if len(line := row.split()) > 9 and line[1:4] == [local_end, remote, "01"]
        }
    _guard(len(sockets) == 1)
    wanted = "socket:[" + sockets.pop() + "]"
    _guard(any(os.readlink(f) == wanted for f in (proc / "fd").iterdir()))


def _listing(*argv):
    return subprocess.run(
        argv, timeout=3, capture_output=True, check=True, text=True, env={"LC_ALL": "C"}
    ).stdout.splitlines()


def _darwin(pins, client_port):
    pid = str(pins.pid)
    argv = _listing("/bin/ps", "-ww", "-p", pid, "-o", "uid=", "-o", "command=")
    _guard(len(argv) == 1 and argv[0].split() == [str(os.getuid()), *pins.argv])
    txt = _listing("/usr/sbin/lsof", "-nP", "-a", "-p", pid, "-d", "txt", "-Fin")
    inode = None
    paths = {}
    for item in txt:
        if item.startswith("i"):
            inode = item[1:]
        if item.startswith("n"):
            paths[item[1:]] = inode
    _guard(paths.get(str(pins.binary)) == str(pins.binary.stat().st_ino))
    _guard(
        {k for k in paths if ".gguf" in k.lower()} == {str(pins.weights)}
        and paths[str(pins.weights)] == str(pins.weights.stat().st_ino)
    )
    if client_port is not None:
        sockets = _listing(
            "/usr/sbin/lsof",
            "-nP",
            "-a",
            "-p",
            pid,
            "-iTCP",
            "-sTCP:ESTABLISHED",
            "-Fn",
        )
        _guard(f"n{HOST}:{PORT}->{HOST}:{client_port}" in sockets)


def attest(pins, client_port=None):
    try:
        _guard(pins is not None and pins == configured())
        binary = _stamp(pins.binary)
        model = _stamp(pins.weights)
        _guard(os.access(pins.binary, os.X_OK))
        _check_file(pins.binary, binary, pins.binary_sha, False)
        _check_file(pins.weights, model, pins.weights_sha, True)
        if sys.platform == "linux":
            _linux(pins, client_port)
        elif sys.platform == "darwin":
            _darwin(pins, client_port)
        else:
            _guard(False)
        _guard(binary == _stamp(pins.binary) and model == _stamp(pins.weights))
        return digest(
            [pins.argv, pins.binary_sha, pins.weights_sha, binary, model, pins.pid]
        )
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        raise local.Unavailable("not_verified") from None


def _request(pins, payload):
    conn = HTTPConnection(HOST, PORT, timeout=40)
    try:
        conn.connect()
        conn.auto_open = False
        _guard(
            conn.sock
            and conn.sock.getpeername() == (HOST, PORT)
            and conn.sock.getsockname()[0] == HOST
        )
        stamp = attest(pins, conn.sock.getsockname()[1])
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps(payload, ensure_ascii=False).encode(),
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        if response.status in {429, 503}:
            raise local.Unavailable("busy")
        if (
            response.status != 200
            or response.getheader("Content-Encoding", "identity") != "identity"
        ):
            raise local.Unavailable("unavailable")
        raw = response.read(local._MAX_RESPONSE + 1)
        if len(raw) > local._MAX_RESPONSE:
            raise local.Unavailable("invalid")
        _guard(stamp == attest(pins))
        return json.loads(raw, object_pairs_hook=local._unique)
    except TimeoutError:
        raise local.Unavailable("timeout") from None
    except (OSError, HTTPException):
        raise local.Unavailable("unavailable") from None
    except (ValueError, RecursionError):
        raise local.Unavailable("invalid") from None
    finally:
        conn.close()


def decode(response, topics, count):
    if not isinstance(response, dict) or response.get("model") != ALIAS:
        raise local.Unavailable("model_changed")
    choices = response.get("choices")
    if (
        not isinstance(choices, list)
        or len(choices) != 1
        or not isinstance(choices[0], dict)
    ):
        raise local.Unavailable("invalid")
    item = choices[0]
    message = item.get("message")
    if item.get("finish_reason") != "stop":
        raise local.Unavailable("incomplete")
    if (
        not isinstance(message, dict)
        or message.get("role") != "assistant"
        or message.get("function_call")
        or message.get("tool_calls")
    ):
        raise local.Unavailable("invalid")
    return local._decode(
        {"model": ALIAS, "done": True, "done_reason": "stop", "message": message},
        ALIAS,
        topics,
        count,
    )


def classify(lines, topics, config):
    pins = configured()
    _guard(
        pins
        and pins.weights_sha == config["digest"]
        and pins.binary_sha == config["binary"]
    )
    stamp = attest(pins)
    instructions, text = local.prompt(lines)
    if (
        len((instructions + text).encode()) + 768 + local._OUTPUT > local._CONTEXT
        or not 0 < len(lines) <= 24
    ):
        raise local.Unavailable("budget")
    keys = [str(i) for i in range(1, len(lines) + 1)]
    schema = {
        "type": "object",
        "required": keys,
        "additionalProperties": False,
        "properties": {
            k: {
                "type": "array",
                "items": {"type": "string", "enum": list(topics)},
                "maxItems": 6,
            }
            for k in keys
        },
    }
    start = monotonic()
    response = _request(
        pins,
        {
            "model": ALIAS,
            "stream": False,
            "temperature": 0,
            "max_tokens": local._OUTPUT,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": text},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "clause_topics",
                    "strict": True,
                    "schema": schema,
                },
            },
        },
    )
    _guard(stamp == attest(pins))
    return decode(response, topics, len(lines)), {
        "generation_ms": round((monotonic() - start) * 1000)
    }
