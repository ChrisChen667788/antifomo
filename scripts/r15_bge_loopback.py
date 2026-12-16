"""Disposable embedding endpoint for the isolated synthetic Product trial only."""
import argparse
import json
import os
from functools import lru_cache
from http.server import HTTPServer, BaseHTTPRequestHandler

os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
from r15_memos_batch import DEFAULT_MODEL
import torch
from transformers import AutoModel, AutoTokenizer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        if self.path != "/v1/embeddings" or not 0 < length < 262144:
            return self.send_error(400)
        payload = json.loads(self.rfile.read(length))
        texts = payload["input"]
        if isinstance(texts, str):
            texts = [texts]
        if not isinstance(texts, list) or not 0 < len(texts) <= 128 or not all(isinstance(t, str) for t in texts):
            return self.send_error(422)
        result = dict(object="list", model="bge-large-zh", data=[
            dict(object="embedding", embedding=embed(text), index=i) for i, text in enumerate(texts)])
        body = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@lru_cache(maxsize=128)
@torch.inference_mode()
def embed(text):
    tokens = tokenizer(text, truncation=True, max_length=512, return_tensors="pt")
    return torch.nn.functional.normalize(model(**tokens).last_hidden_state[:, 0], dim=1)[0].tolist()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    options = parser.parse_args()
    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(options.model,local_files_only=True)
    model = AutoModel.from_pretrained(options.model,local_files_only=True).eval()
    with HTTPServer(("127.0.0.1",options.port), Handler) as server:
        server.serve_forever()
