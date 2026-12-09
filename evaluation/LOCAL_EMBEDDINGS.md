# Optional local embedding benchmark

The CPU adapter uses the MIT-licensed `BAAI/bge-small-en-v1.5`, a 384-dimensional
English retrieval model with a 512-token input limit. The benchmark used its
34,014,426-byte quantized ONNX file. `all-MiniLM-L6-v2` is another 384-dimensional
English candidate with Apache-2.0 licensing and a default 256-word-piece limit.
MiniLM received a model-card review only.
[BGE model card](https://huggingface.co/BAAI/bge-small-en-v1.5),
[Pinned quantized BGE file](https://huggingface.co/BAAI/bge-small-en-v1.5/blob/c5ac6c397e27c80e0229ec647987f2e553fc0ba9/onnx/model_quantized.onnx),
[MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)

From the project root in PowerShell, use the KIP virtual environment and place the
model files in the ignored `.data` directory. The application loads the files on
the first local embedding request.

```powershell
.venv\Scripts\python.exe -m pip install onnxruntime tokenizers
$kipModelDir = '.data/models/bge-small-en-v1.5'
$kipModelUrl = 'https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/c5ac6c397e27c80e0229ec647987f2e553fc0ba9'
New-Item -ItemType Directory -Force -Path $kipModelDir | Out-Null
curl.exe -fLsS "$kipModelUrl/onnx/model_quantized.onnx" -o "$kipModelDir/model.onnx"
curl.exe -fLsS "$kipModelUrl/tokenizer.json" -o "$kipModelDir/tokenizer.json"
Get-FileHash "$kipModelDir/model.onnx", "$kipModelDir/tokenizer.json" -Algorithm SHA256
$env:PYTHONPATH = 'backend'
.venv\Scripts\python.exe -m evaluation.run_local_embedding_benchmark
```

The model SHA-256 is `6c9c6101a956d62dfb5e7190c538226c0c5bb9cb27b651234b6df063ee7dbfe4`.
The tokenizer SHA-256 is `d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66`.
For an optional remote comparison, run the same benchmark with `--provider gemini`.
It sends the fixed synthetic corpus in one document request and one query request.

The sample uses 14 synthetic passages and 18 labeled queries across English,
Spanish, French, and Hindi. It measures cosine ranking and provider timings.

| Provider | Overall MRR | Hit@1 | Hit@3 | Hit@5 | Recall@5 | English MRR | Same-language non-English MRR | Cross-language MRR |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Quantized BGE (384d) | 0.7423 | 0.6667 | 0.7778 | 0.8333 | 0.8333 | 0.9167 | 0.9167 | 0.1322 |
| Gemini Embedding 2 (768d) | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

On Windows 11 with an Intel Core i3-10105, ONNX Runtime 1.30.0, and two inference
threads, BGE embedded the first batch in 0.948 s and processed 40.32 passages/s
over 12 warm batches. Single-query embedding latency was 13.48 ms p50 and 19.18 ms
p95. The run used about 160.1 MiB peak process RAM and an average 1.99 CPU cores
during warm batches. Model and tokenizer consumed 33.1 MiB of disk space. Gemini's
first document batch took 1.932 s and its 18-query batch took 1.443 s. Timings
exclude vector-store writes. The sample is synthetic, and the Ryzen 3 5300U target
hardware remains unverified. BGE remains an experimental opt-in for primarily
English workloads.
