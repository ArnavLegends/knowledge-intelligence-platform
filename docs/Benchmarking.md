# KIP research and engineering evaluation

## Frozen retrieval research

The v1.2 study compared candidate treatments against labeled document retrieval datasets. **MRR** averages the reciprocal rank of the first relevant result, with a miss contributing zero. **Hit@k** measures the fraction of queries with at least one relevant result in the first `k` positions. The expanded dense control used Gemini Embedding 2 (768 dimensions) and Qdrant, with fixed 1,000-character chunks, 200-character overlap and top-5 retrieval. It contained 50 documents and 80 labeled cases. [Dataset](../benchmarks/kip_v1_2_expanded_benchmark.json) · [Frozen control](../benchmarks/kip_v1_2_expanded_baseline_20261014_112147.json)

| Treatment | MRR | Historical outcome |
| --- | ---: | --- |
| Expanded dense control | 0.7623 | Hit@1 0.6875, Hit@3 0.8375 and Hit@5 0.8750. Retrieval P95 was 643.0 ms, and a long upstream timeout/retry materially raised the mean. |
| Cross-encoder reranker | 0.7762 | Failed the adoption target and latency guardrail. End-to-end P95 was 1,691.5 ms. |
| BM25+dense RRF | 0.7094 | Lower MRR than the expanded dense control. |
| Sentence-boundary chunking | 0.7471 | Lower MRR than the expanded dense control. |
| Context optimization | 0.7542 | Reduced admitted context but lost retrieval coverage under the original criteria. |

The separate asymmetric input-formatting pilot used 18 documents and 25 cases. Its formatted and raw text runs tied at 0.9133 MRR. Its scores are comparable within the pilot. The five candidate treatments retained the dense research baseline. [Experiment tables and criteria](evaluation/v1.2_research_synthesis.md) · [Formatting pilot](evaluation/v1.2_formatting_experiment.md) · [Results and scripts](../benchmarks)

The preregistered work, frozen results, negative findings, and [unpublished paper materials](../paper/README.md) remain in the repository. The [independent-corpus protocol](evaluation/v1.5_generalization_protocol.md) is a draft without recorded results.

### Decision method

The expanded benchmark set an overall MRR target of 0.8200 and checked latency and multi-concept guardrails. Its labeled cases tested terminology, paraphrases, hard negatives, multi-concept questions, boundaries and questions across documents. Scores measure retrieval rank on this corpus. Publication quality, statistical significance and generalization to another corpus are outside that evidence.

- Asymmetric prefixes left pilot MRR unchanged. One improvement was offset by one regression.
- Cross-encoder reranking improved some boundary cases and Hit@5, but exceeded the recorded +300 ms P95 guardrail and reduced multi-concept MRR below 1.0000.
- BM25+dense fusion improved some terminology hits while losing ground on paraphrases. Keyword overlap sometimes elevated distractors.
- Sentence-boundary chunking improved some boundary and terminology results. Its smaller chunks lost context on thematic and hard-negative cases.
- Context optimization reduced admitted context by about 46% and truncated relevant lower-ranked evidence on three cases.

The current exact-identifier lookup is a product-specific alternative for exact matches. It was evaluated separately from the historical broad fusion experiment.

Run the offline auditor from the root:

```text
python -m evaluation.validate_benchmark_metrics
```

The auditor verifies recorded metrics for seven frozen artifacts. It performs a reproducibility check over retained results without calling a provider.

## v2.0 engineering workloads

The runs below characterize specific implementation behavior under controlled conditions. Times are wall-clock measurements for those fixtures. They do not extrapolate to production-scale corpus quality, concurrency or all hardware.

| Experiment | Conditions | Observed result |
| --- | --- | --- |
| Exact identifier passage index | 2,000 synthetic documents, 200,000 passages, SQLite lexical index, 11 labeled identifier queries | All 11 expected documents found. Index build 40.491 s, 84,111,360 bytes on disk. First lookup 12.126 ms, median for next ten 6.888 ms. |
| Corpus coverage and continuation | 6/20/48-document deterministic fixtures, per-document vector lookup compared with indexed outlines | Initial unique citation counts changed from 6/6/6 to 6/20/20. Outline-ready paths performed zero per-document vector searches. Continuing the 48-document fixture cited 20 additional distinct documents. |
| Embedding request reuse | 160 duplicate-heavy inputs with a 16-input batch cap and scripted provider | Ten baseline calls, one cold call with reuse, and zero calls with a warm cache. Cache reuse is scoped to a workspace. |
| Checkpoint recovery | Scripted provider quota interruption and new worker against the same SQLite state | One successful result was reused after restart. One additional call completed the remaining unique input after two pre-interruption calls. |
| Pending ingestion and analytics | Windows and in-memory Chroma with deterministic embeddings, one CSV with 1,000,000 rows and 80,000,022 bytes | A simulated quota pause left the retained CSV available to analytics. Analytics took 0.028 s over the first 20,000 rows and disclosed the bound. Resume and publication took 2.407 s for 724 chunks. Peak process RSS was 205.6 MiB. |
| Mixed-format provenance | Small labeled synthetic corpus; local lexical retrieval, Poppler and portable Tesseract in the OCR run | Eight cases without OCR and nine with OCR. MRR and Recall@5 were 1.00 in both runs. Ten source references were verified in the OCR run. |
| Browser integration | Earlier production React build, Chromium and isolated SQLite/Chroma with scripted providers | A seven-file batch took 3.621 s, a 123,393-byte upload took 1.881 s, two dataset operations took 614 ms and a scoped question took 168 ms. The timings include browser and job polling overhead. |
| Frontend entry JavaScript | Vite 6.4.6 builds of the previous release commit and the intelligence/scalability milestone | Entry fell from 1,142.71 to 237.65 kB minified, and from 331.36 to 73.19 kB gzip. Lazy Mermaid chunks still triggered large-chunk warnings. |

Outlines lowered the six-document scripted fixture's processing time from 4.27 to 2.45 ms. The 20- and 48-document cases did more coverage work, increasing fixture time from 1.85 to 2.89 ms and from 2.12 to 5.00 ms. Unique citations, search calls and execution time measure the scripted workflow. They leave natural-language claim evaluation open. The lexical scale fixture exercises SQLite, without vector ingestion at those counts. [Tracker measurements](IMPLEMENTATION_TRACKER.md#measured-results) · [Passage scale runner](../evaluation/run_passage_scale.py) · [Mixed-format evaluation](../evaluation/MIXED_FORMAT_RETRIEVAL.md)

## Local versus remote embeddings

The small comparison used 14 synthetic passages and 18 labeled English, Spanish, French and Hindi queries. Quantized BGE achieved 0.7423 overall MRR and 0.9167 English MRR, dropping to 0.1322 for cross-language queries. Gemini Embedding 2 achieved 1.0000 on this set with two live calls. Timings excluded vector writes.

BGE on Windows 11 with a Core i3-10105 used two inference threads. First-batch time was 0.948 s, warm rate was 40.32 passages/s, and warm query p50/p95 were 13.48/19.18 ms. Peak process memory was 160.1 MiB. The Ryzen 3 5300U target remains unmeasured. [Benchmark, model revision and repro commands](../evaluation/LOCAL_EMBEDDINGS.md)

## Release verification

The final stabilization run recorded 552 backend tests and six production Chrome scenarios. In the latter fixture, seven uploads took 3.621 s, two analytics operations 619 ms, and a scoped answer 211 ms. The final entry bundle was 248.17 kB minified and 75.84 kB gzipped. Browser timings include application and polling overhead with scripted providers. One live Gemini assessment took about 7.91 s for six synthetic files and cited two files in a two-line answer. Docker could not be tested on that machine. [Current acceptance record](CURRENT_STATUS.md#release-verification)
