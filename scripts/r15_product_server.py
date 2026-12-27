"""Launch the optional, isolated upstream Python Product trial against disposable loopback services.

Use a separate interpreter with dependencies prepared in advance. This is never imported by Anti-FOMO.
"""
import argparse
import os
from pathlib import Path
import secrets
import sys
import tempfile


def serve(args):
    ports = [args.bolt, args.qdrant, args.embed, args.ollama, args.product]
    if args.redis:
        ports.append(args.redis)
    if len(set(ports)) != len(ports) or not all(1024 <= n < 65536 for n in ports):
        raise ValueError("Use distinct temporary ports above 1023")
    src = args.src.resolve(strict=True)
    if not (src / "memos/api/server_api.py").is_file():
        raise ValueError("Expected the upstream src directory")
    deps = [str(path.resolve(strict=True)) for path in args.deps]
    cache = args.hf_home.resolve(strict=True)
    ticks = args.tiktoken_cache.resolve(strict=True)
    base = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="af-r15-mos-") as tmp:
        work = Path(tmp)
        llm = f"http://127.0.0.1:{args.ollama}/v1"
        settings = dict(
            PATH=os.environ["PATH"], LANG="en_US.UTF-8", HOME=tmp, HF_HOME=str(cache),
            TIKTOKEN_CACHE_DIR=str(ticks), HF_HUB_OFFLINE="1", NO_PROXY="*",
            PYTHON_DOTENV_DISABLED="1", MEMOS_BASE_PATH=str(work / "prod"),
            FILE_LOCAL_PATH=str(work / "files"), NEO4J_URI=f"bolt://127.0.0.1:{args.bolt}",
            QDRANT_HOST="127.0.0.1", QDRANT_PORT=str(args.qdrant), OPENAI_API_BASE=llm,
            OPENAI_BASE_URL=llm, MEMRADER_API_BASE=llm, MOS_CHAT_MODEL="qwen3.5:0.8b",
            MEMRADER_MODEL="qwen3.5:0.8b", MOS_EMBEDDER_BACKEND="universal_api",
            MOS_EMBEDDER_PROVIDER="openai", MOS_EMBEDDER_MODEL="bge-large-zh",
            MOS_EMBEDDER_API_BASE=f"http://127.0.0.1:{args.embed}/v1", EMBEDDING_DIMENSION="1024",
            MOS_MAX_TOKENS="512", MEMRADER_MAX_TOKENS="512", MOS_RERANKER_BACKEND="cosine_local",
            MOS_FEEDBACK_RERANKER_BACKEND="cosine_local", ENABLE_INTERNET="false",
            ENABLE_CHAT_API="false", TOKENIZERS_PARALLELISM="false",
            MEMSCHEDULER_USE_REDIS_QUEUE="true" if args.redis else "false",
        )
        if args.redis:
            settings.update(MEMSCHEDULER_REDIS_HOST="127.0.0.1", MEMSCHEDULER_REDIS_PORT=str(args.redis),
                            REDIS_HOST="127.0.0.1", REDIS_PORT=str(args.redis), MOS_EMBEDDER_TIMEOUT="15")
        for key in ("OPENAI_API_KEY", "MOS_EMBEDDER_API_KEY", "NEO4J_PASSWORD", "MEMRADER_API_KEY", "MOS_API_KEY"):
            settings[key] = secrets.token_hex(16)
        os.environ.clear()
        os.environ.update(settings)
        sys.path[:0] = [str(src), *deps]

        def audit(event, params):
            if event == "socket.connect" and isinstance(params[1], tuple):
                host, port = params[1][:2]
                if host != "127.0.0.1" or port not in ports:
                    raise PermissionError("Test services must be on the declared loopback ports")

        sys.addaudithook(audit)
        for name in ("prod","files"):
            (work / name).mkdir()
        os.chdir(work)
        try:
            import uvicorn
            uvicorn.run("memos.api.server_api:app",host="127.0.0.1",port=args.product,log_level="warning")
        finally:
            os.chdir(base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("bolt","qdrant","embed","ollama","product","redis"):
        parser.add_argument("--" + field, type=int, required=field!="redis")
    for field in ("src","hf-home","tiktoken-cache"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--deps", type=Path, action="append", default=[])
    serve(parser.parse_args())
