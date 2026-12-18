# ESP32 model comparison — 2026-12-18

Baseline source commit: [1ea4cdc](https://github.com/gat45/p4/commit/1ea4cdc04e5f0e0f5a3b544ef756aff92bf79c93).
See [model-first benchmark](../2026-12-18-model-first/README.md) for experimental conditions.
The full logs, source benchmark JSON, evidence and publication receipts are retained in the private MemLLM project archive. The metrics here are derived from that source. No P4 hardware run, new training, checkpoint promotion or competitive benchmark was performed in this comparison.

| Model | Parameters | INT3 payload (bytes) | Mean PPL | Top-1 | Ideal FP16 state (bytes) |
|---|---:|---:|---:|---:|---:|
| bounded minGRU |331200|150144|58.81|21.77%|448|
| Transformer L3 |324768|149952|95.04|17.19%|36864|
| Transformer L1 |319248|144288|82.24|18.50%|18432|

Three seeds, same French synthetic corpus, vocabulary and token budget; not equal FLOPs.
INT3 minGRU PPL is 38.13% below L3 in this test. FP16 persistent state is not total RAM. The new minGRU C/P4 runtime remains unvalidated. External model results below are author-reported, not directly comparable in quality or throughput.

| Project | Parameters | Format | Device | Reported tok/s |
|---|---:|---|---|---:|
| [DaveBben ESP32-LLM](https://github.com/DaveBben/esp32-llm) |260K|FP32|S3|19.13|
| [doryiii ESP32-LLM](https://github.com/doryiii/esp32-llm) |3.3M|INT8|S3|~12|
| [Micro-LM Pico](https://github.com/adesgautam/micro-lm) |207K|ternary|ESP32|15.8|
| [slvDev TinyStories](https://huggingface.co/slvDev/esp32-ai-tinystories) |28.9M|INT4 PLE|S3|9.88|
| [slvDev P4 port PR #24](https://github.com/slvDev/esp32-ai/pull/24) |28.9M|mixed|P4|63 (unmerged PR, author-reported)|
| [PFor](https://github.com/cyfrit/p-for-llm) |180.9M total|mixed ternary|P4|~9|

Total MoE/PLE parameters are not active parameters. Separate device models, vocabularies and tasks. No ranking of language quality across these checkpoints. Results assessed 2026-12-18.

Recompute the aggregate using the archived source benchmark (owner's private archive):
```sh
python compare_metrics.py /path/to/scale.json --out metrics.json
```
The script verifies complete seed coverage and consistent sizes. The expected source SHA-256 is recorded in metrics.json. No external weights are included. Continue with new held-out language data, properly trained ternary/INT3/INT4, streaming C equivalence and hardware benchmarks.
