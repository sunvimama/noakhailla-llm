# Noakhailla conversational QLoRA pilot

**[Completed evaluation and agent handoff with all 145 replies](evaluations/pilot01/RESULT_HANDOFF.md)** · [Results index](evaluations/pilot01/README.md) · [Individual scenarios](evaluations/pilot01/scenarios/)

The completed pilot used a local RTX 3070 and the versions in requirements-system.txt. Step 70 is a candidate for further testing. Dialect quality, repetition and reasoning still need work. No adapter has been selected and Batch 89 remains sealed. The repository includes the independent benchmark and model replies. It excludes raw conversations, private validation probes, model files, training state and exports of personal chats.

### PowerShell on the original machine

Run these commands from the project directory to inspect step 70 without locking a selection.

```powershell
$python312 = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
& $python312 chat.py --run pilot01 --step 70
```

For another machine, use a matching CUDA-enabled installation and supply the original data and local adapters separately. The review files can be read directly without installing Python.

Start with [RUN_COMMANDS.md](RUN_COMMANDS.md) in Windows CMD. All paths used by Python are relative to the project. Training, evaluation, chat and merging run only when explicitly invoked. No model or adapter is included.

## Data and dialect

On this Windows machine use the existing Python 3.12 installation and `python check_environment.py --system`. The installed versions are recorded in requirements-system.txt. The separate requirements.txt pins describe the original clean-install option.

Run `python export_pilot.py` to regenerate the inspectable IDs and labels in data/tokenized and the epoch schedule in reports/epoch-plan.json. The trainer rechecks and reconstructs these from the verified JSONL using the same tokenizer and sampler. It never needs to trust a stale export. Batch 89 is excluded from this operation.

After shuffling, the sampler exchanges whole conversations to limit clustering of the word heda in assistant answers. The default limit is two occurrences per optimizer update. With seed 42 and eight dialogues per update, this reduces the maximum from five to two. All 1,127 training conversations still occur exactly once per epoch, with 160 occurrences of the word. This is an ordering heuristic and does not change the loss function. Set `max_heda_per_update: null` to revert to a plain deterministic shuffle. Recompute the base report after any change to the configuration so comparison signatures match.

Preparation looks first beside the scripts, then one directory above, preferring the extracted noakhailla folder to the named archive. For another location use `python prepare_data.py --source "path to noakhailla"`. A partial source fails without mixing in another folder. ZIP input is read by unique allowed basename with path and size checks. Only the six listed text files and the nested NK reference PDF are written. No archive member supplies a destination path.

| Input | Conversations | Assistant turns | Use |
|---|---:|---:|---|
| Pilot Train | 1,127 | 2,955 | Training only |
| Pilot Validation | 60 | 153 | Validation and warning probes |
| Chat 89 | 20 | 81 | Post-selection only |
| Chat 90 | 20 | 84 | Future |
| Chat 91–96 | 120 | 446 | Future |
| Chat 97–102 | 120 | 437 | Future |

Original source files remain untouched. Look under data/raw for pilot and held-out copies, data/processed for conversational JSONL, data/future for isolated expansion files and data/reference for nk_samples.pdf. Legacy files, previous adapters, reference text and synthetic sources never enter pilot training. IDs are source-local strings. Each example contains source, conversation_id and messages. The 2–12 message limit excludes the system prompt. Newlines within turns are retained. Plain text without speaker markers continues the current turn. A literal line beginning with a speaker marker is interpreted as a turn boundary.

Preparation counts records, checks alternating roles and quarantines malformed blocks with their source and reason. Check data/quarantine and data/manifest.json on any failure. The manifest gates later use and records SHA-256 digests. Exact normalized duplicate conversations within or across active splits block the pilot. reports/overlaps.json lists matches by split and ID. Near matches use Jaccard similarity of word trigrams with turn separators at 0.80 or higher. Shared user prompts and near matches need human judgment. The overlap check cannot prove semantic independence. No automatic deduplication or dialect correction occurs.

The extracted corpus had zero exact and near conversation matches under those rules. Seven shared prompt occurrences involved future batches, each only one or two words. The offline lexical audit counted 160 occurrences of heda in 156 training replies (5.28%) and 11 occurrences in 11 validation replies (7.19%). The most common training opening was taile, in 219 replies. These are corpus measurements, not model results.

Use the human-corrected NK samples as the authority. Read each review flag in context. For instance, heda can mean “that”, hani means water, haf means snake, and goda begga refers to the entire thing. Informal tui may go with aibi or loibi. Respectful anne may go with aiben or khaiben. Quotations and mixed addressees can trigger false alarms. The audit counts supplied vocabulary and flags possible mismatches, Bengali script, repeated trigrams and repeated heda. It never replaces expressions. The frequency list uses a descriptive one-percent cutoff. The optional offline command `python audit_data.py --lexical-only` writes reports/lexical.json. The full audit adds native template and supervised token distributions for train and validation.

## Formatting and training

The model and immutable Hugging Face revision are in configs/pilot.yaml. Edit both together to change the base. Use a supported local-code-free causal instruction model with safetensors, a native chat template, a lossless tokenizer and a single EOS immediately following each answer. Rerun audit, native tests and inspection after any change. The Qwen template has no generation blocks. src/masking.py compares the rendered generation prefix for every turn with the corresponding complete conversation. It verifies exact token prefixes and decoded answer plus EOS, leaving the assistant header, user, system, padding and newline after EOS masked with -100. Tokenization adds no extra specials. Oversized or unsupported examples stop preparation for training and are listed in data/quarantine. Change max_sequence_length and recheck memory if that happens. Never silently truncate answers.

A custom single-GPU PyTorch loop uses Hugging Face Datasets for tokenized examples, Transformers for generation and scheduling, Accelerate-backed placement, PEFT LoRA and bitsandbytes NF4 with double quantization and AdamW8bit. Direct control of shifted labels and token-weighted loss avoids needing a TRL template-dependent collator. There is no packing. For single-example Qwen batches, only positions predicting labeled tokens are projected onto the vocabulary. A generic dense path handles other supported models and larger microbatches. The final short accumulation group uses its own actual target count. No user loss contributes to the mean.

The default effective batch is eight conversations. One shuffled epoch has 141 updates and four checkpoint validations. Seeds and versions are recorded. BF16 is preferred with FP16 gradient scaling as fallback. Nonfinite losses or gradient norms abort the run. Free-memory checks at 3.5 GiB for pilot and 2.5 GiB for reduced mode are early warnings enforced before loading. They cannot predict exact peak VRAM. Low-memory overrides use rank 8 on query and value projections and half-precision frozen embeddings. The smoke test performs three updates and a validation in its own output tree. It cannot prove that every longer example will fit.

A normal run writes the resolved settings, session CSVs, checkpoint adapters, optimizer, scheduler, scaler and RNG state, train_loss.png and validation_loss.png to outputs/runs/RUN. TensorBoard reads logs. Only complete checkpoint directories are eligible for resume. An interrupted interval is replayed from the preceding checkpoint. No completed checkpoint is overwritten. The graph keeps the newest entry per step across sessions. Keep data, code, environment and configuration unchanged for resume. GPU operations may still vary slightly between runs. Only resume your own trusted local training state.

## Selection and general ability

After evaluation, open the local file `reports/pilot.html`. Rebuild it with `python pilot_report.py`. The separate `python audit_reference.py` command reads the explicitly corrected Batch 10 lines on pages 71–74 of the supplied NK PDF after checking its heading. It excludes parenthetical glosses from the matching key. It compares normalized whole turns in train and validation, without appending reference text or assuming short matches prove provenance. The results are in reports/reference-overlap.json.

Each full checkpoint includes a short greedy generation check on eight first questions from validation. See session-*/probe-STEP.json and TensorBoard. These probes provide early warnings. Detailed comparison uses the 24 independent diagnostic scenarios in configs/diagnostics.json, including generated multi-turn histories. Exact diagnostic user prompts are checked against training. All candidates use identical generation settings and per-turn seeds. Histories can diverge when models answer differently.

Validation loss is the total negative log likelihood divided by the number of supervised tokens. Perplexity is its exponential. Evaluation also reports within-response excess n-grams divided by total n-grams, repeated openings and phrases, word diversity, empty answers, Bengali script, register flags, word counts, retokenized response lengths and heda frequency. A response fraction above 20%, any multiple-heda response, repeated trigram fraction above 15% or any empty reply triggers review. Thresholds are configurable heuristics, not targets. No word ban or keyword insertion is used. Generation uses the requested repetition penalty of 1.05.

The small factual and context checks count exact expected words or numbers. Paired counts show which base hits were retained or lost. A wrong explanation can contain the right number. Use comparison.html and human-STEP.csv to judge authenticity, grammar, naturalness, relevance, factual correctness, memory and repetition. Read follow-ups in order. One possible rubric is 1–5 with 5 best, using 5 for no unwanted repetition. Leave irrelevant fields blank and include examples in comments. Existing reviewer sheets are preserved. No score is filled for a human. Reject checkpoints with loops or clear capability regressions, even at low loss. You may defer selection entirely.

Select one checkpoint explicitly before using Batch 89. The final report uses gold preceding turns for each question and stores references alongside responses. Do not tune on those results. Future batches remain excluded. Keep original data, logs, exports and evaluation outputs private.

## Local generation

Run `python chat.py` or `python app.py` for the cached base alone. Use `--run pilot01` for your selection, `--run pilot01 --step 70` to inspect a particular completed checkpoint or `--adapter "local directory"` for an explicit compatible safetensors adapter. For another cached base supply both `--base` and `--revision`. The Gradio session lets you switch between the loaded base and specified adapter. Switching clears the displayed history. Gradio is loopback only and sharing is disabled.

Both interfaces stream answers, retain full history for JSON export and omit oldest complete pairs from generation when needed. A single oversized question is rejected. Controls include `--temperature`, `--top-p`, `--repetition-penalty`, `--max-new-tokens`, `--context-window` and `--system-prompt`. Temperature zero selects greedy decoding. The default inference prompt matches the one embedded during preparation. Preserve the original settings when comparing candidates. Optional merging uses an unquantized CPU base and requires more system memory than inference. The merged model may differ slightly from 4-bit inference.

## Compatibility references

The [official PyTorch index](https://download.pytorch.org/whl/cu126/torch/) lists the Windows CPython 3.12 wheel. The [PyTorch installer matrix](https://pytorch.org/get-started/previous-versions/) and [bitsandbytes 0.49 instructions](https://huggingface.co/docs/bitsandbytes/v0.49.0/en/installation) cover CUDA 12.6 and Windows x64. The [Qwen snapshot](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/tree/989aa7980e4cf806f80c7fef2b1adb7bc71aa306), [template](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct/raw/main/tokenizer_config.json), [Qwen2 forward implementation](https://github.com/huggingface/transformers/blob/v4.57.3/src/transformers/models/qwen2/modeling_qwen2.py) and [PEFT quantization guide](https://huggingface.co/docs/peft/v0.18.0/en/developer_guides/quantization) informed the implementation. Direct dependencies are pinned. The environment check verifies versions, pip consistency, GPU capability and a real NF4 round trip. The CUDA 12.8 system configuration passed NF4 checks, training and checkpoint evaluation on the target machine.
