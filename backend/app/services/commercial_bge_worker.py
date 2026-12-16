"""Optional single-use BGE worker. Only called for explicit, local, small-scope supplementation."""
from hashlib import file_digest
import json
from pathlib import Path
import sys


def main():
    import torch
    from transformers import AutoModel, AutoTokenizer

    path = Path(sys.argv[1])
    data = json.load(sys.stdin)
    with (path/"model.safetensors").open("rb") as weights:
        model_hash = file_digest(weights, "sha256").hexdigest()
    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
    model = AutoModel.from_pretrained(path,local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
    texts = ["为这个句子生成表示以用于检索相关文章："+data["query"],*data["cards"]]
    with torch.inference_mode():
        features = []
        for start in range(0,len(texts),8):
            inputs = tokenizer(texts[start:start+8],padding=True,truncation=True,max_length=512,return_tensors="pt")
            features.append(model(**inputs).last_hidden_state[:,0])
        normalized = torch.nn.functional.normalize(torch.cat(features),dim=1)
        scores = (normalized[1:] @ normalized[0]).tolist()
    print(json.dumps({"scores":scores,"watermark":data["watermark"],"model":model_hash}))


if __name__ == "__main__":
    main()
