import os

os.environ.setdefault("EMBEDDINGS", "0")   # tests stay deterministic: BM25-only recall
