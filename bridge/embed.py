"""Short-lived MiniLM encoder. Started with isolated Python and trusted, pinned inputs."""
import json
from pathlib import Path
import re
import sys
import time
import unicodedata


def tokenize(text, vocab):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).replace("_", " ")
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower())
                   if unicodedata.category(c) != "Mn")
    tokens = [101]
    for word in re.findall(r"\w+|[^\w\s]", text):
        pieces = []
        if len(word) > 100:
            word = "[UNK]"
        pos = 0
        while pos < len(word):
            for end in range(len(word), pos, -1):
                key = ("##" if pos else "") + word[pos:end]
                if key in vocab:
                    pieces.append(vocab[key])
                    pos = end
                    break
            else:
                pieces = [100]
                break
        tokens.extend(pieces)
        if len(tokens) >= 63:
            break
    return tokens[:63] + [102]


def run(root, device, texts):
    start = time.perf_counter()
    sys.path.insert(0,str(root/"lib"))
    import openvino as ov
    import numpy as np
    core = ov.Core()
    name = core.get_property(device, "FULL_DEVICE_NAME")
    if device != "CPU" and "intel" not in name.lower():
        raise ValueError("Expected Intel device")
    model = core.read_model(str(root/"model.onnx"))
    model.reshape({port:[1,64] for port in model.inputs})
    before = time.perf_counter()
    compiled = core.compile_model(model, device)
    targets = list(compiled.get_property("EXECUTION_DEVICES"))
    if len(targets)!=1 or targets[0] not in {device,device+".0"}:
        raise ValueError("Unexpected device")
    ready = time.perf_counter()
    vocab = {s:i for i,s in enumerate((root/"vocab.txt").read_text(encoding="utf-8").splitlines())}
    vectors = []
    for text in texts:
        ids = tokenize(text,vocab)
        count = len(ids)
        inputs = dict(input_ids=np.array([ids+[0]*(64-count)],dtype=np.int64),
                      attention_mask=np.array([[1]*count+[0]*(64-count)],dtype=np.int64),
                      token_type_ids=np.zeros((1,64),dtype=np.int64))
        result = compiled({p.any_name:inputs[p.any_name] for p in compiled.inputs})[0]
        vector = result[0,:count].astype(np.float32).mean(axis=0)
        vectors.append(np.round(vector / np.linalg.norm(vector),6).tolist())
    end = time.perf_counter()
    return dict(vectors=vectors, device=targets[0], adapter=name, runtime=ov.__version__,
                compile_s=round(ready-before,4), encoding_s=round(end-ready,4),
                runtime_s=round(end-start,4))


if __name__=="__main__":
    print(json.dumps(run(Path(sys.argv[1]),sys.argv[2],json.load(sys.stdin)),allow_nan=False))
