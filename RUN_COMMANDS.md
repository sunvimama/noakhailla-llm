# Windows CMD runbook

Run commands one stage at a time. Stop at any error. Keep one GPU model process running at a time. The smoke run, pilot and reduced-memory run have distinct names. Only use the optional branches when needed. Commands assume the original workspace on drive E.

## 1. Enter the project

```bat
cd /d "E:\noakhailla ai\noakhailla-llm"
```

The project contains train.py and configs. Use your own drive and folder if moved.

## 2–5. Use the installed Python 3.12 directly

In each new CMD use the following lines after entering the project. This selects the CUDA-enabled Python 3.12 even if Miniconda or another Python comes first. It only changes the current terminal.

```bat
set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%PATH%"
python --version
```

The system already has PyTorch 2.11.0+cu128. The exact direct dependencies for this installation are in requirements-system.txt. Do not reinstall the older requirements.txt over your existing setup. No virtual environment is needed. The original clean-install pins remain available separately in requirements.txt.

## 6. Verify GPU and NF4

```bat
nvidia-smi
python check_environment.py --system
```

Expect the RTX 3070, CUDA 12.8 from torch, free VRAM, BF16 or FP16, and CUDA and NF4 OK. A previous MySQL connector versus protobuf dependency conflict is reported separately because this project does not use MySQL.

## 7. Prepare data

```bat
python prepare_data.py
```

Expect 1127/2955 train, 60/153 validation and 20/81 held out. Future batches total 260/967. Check data\manifest.json for ready true. Repeating this regenerates derived data, leaving originals untouched.

## 8. Audit text and token lengths

```bat
python audit_data.py --offline
python audit_reference.py
python export_pilot.py
```

Uses the cached tokenizer. On a machine without it, omit --offline for the first audit. The export creates token IDs and masked labels in data/tokenized and a reproducible training order in reports/epoch-plan.json. Read reports\audit.json and reports\overlaps.json. Look for template and target token statistics, top openings and flags. Tokenization errors stop the run.

## 9. Run automated tests

```bat
python run_tests.py --native
```

Expect OK with the native tokenizer check included. python -S run_tests.py runs the offline subset and skips the native tokenizer test.

## 10. Inspect assistant labels

```bat
python inspect_tokens.py --split train --id 1
```

Verify all three answers in decoded supervision, each ending in <|im_end|>. The header, system, user, role markers and trailing separator must be masked or absent.

## 11. Download the pinned base

```bat
python download_model.py
```

Expect Cached base and a local Hugging Face snapshot path. Existing files are reused.

## 12. Evaluate the original model

```bat
python evaluate.py base
python pilot_report.py
```

Expect validation loss and diagnostic generation metrics in reports\<signature>\base.json. The hash identifies the data, configuration and diagnostic prompts.

## 13. Run a smoke test

```bat
python train.py --run smoke01 --smoke
```

Expect three optimizer steps, validation and outputs\smoke\smoke01\checkpoint-3. Stop and investigate nonfinite losses or CUDA errors. Never resume the pilot from smoke weights.

## 14. Train the pilot

```bat
python train.py --run pilot01
```

Use a new name for each new run. Expect 141 optimizer steps with adapters at 35, 70, 106 and 141. Watch progress, ETA, gradient norms, losses, peak memory and probe warnings. Completion creates outputs\runs\pilot01\complete.json.

## 15. Monitor in a second CMD while training

```bat
cd /d "E:\noakhailla ai\noakhailla-llm"
set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%PATH%"
python -m tensorboard.main --logdir logs --host 127.0.0.1 --port 6006
```

Open http://127.0.0.1:6006 in your browser. Stop this server with Ctrl+C when done.

## 16. Resume only after interruption

```bat
python train.py --run pilot01 --resume
```

Skip this if training completed. Close any other training process first. Resume uses the latest completed checkpoint, or restarts from the pinned base if none finished. Prior session logs remain. A completed run rejects resume.

## 17. Evaluate checkpoints

```bat
python evaluate.py checkpoints --run pilot01
```

Expect one report per step in outputs\runs\pilot01\evaluation. This uses validation and the independent diagnostic prompts. Close other GPU processes first.

## 18. Compare and explicitly select

```bat
python compare_models.py --run pilot01
start "" "outputs\runs\pilot01\comparison.html"
python compare_models.py --run pilot01 --select
```

Review the HTML and human-*.csv sheets against data\reference\nk_samples.pdf. Enter one listed step when prompted. Press Enter to defer if none is acceptable. Flagged selections require REVIEWED. The command locks selected.json once per run. The next stages require a selection.

## 19. Chat in CMD

```bat
python chat.py --run pilot01
```

Use /export to save JSON, /reset to clear history and /quit to free the GPU before launching Gradio.

## 20. Open local Gradio

```bat
python app.py --run pilot01
```

Open the printed 127.0.0.1 address. Choose the base or selected adapter in the interface. Stop the server with Ctrl+C before final testing.

## 21. Final unseen evaluation

```bat
python evaluate.py final --run pilot01
```

After locking your choice, run once. Expect 20 conversations, 81 generated replies with references and assistant-only loss in outputs\runs\pilot01\final89.json. Keep this result out of selection and tuning.

## 22. Optionally merge

```bat
python merge_adapter.py --run pilot01
```

Uses a fresh unquantized CPU base in FP32, checks the merge, then saves a standalone BF16 model and tokenizer under merged-checkpoint-STEP in the run. Allow several GB of disk and adequate system RAM. It refuses an existing destination.

## 23. Use low VRAM if needed

```bat
python evaluate.py base --config low_vram
python train.py --config low_vram --run leansmoke01 --smoke
python train.py --config low_vram --run lean01
python evaluate.py checkpoints --config low_vram --run lean01
python compare_models.py --config low_vram --run lean01 --select
```

This is an alternate path from step 12 for memory pressure. Use it before the final test. Keep --config low_vram and --run lean01 on resume, comparison, chat, Gradio, final testing and merge. During selection, open outputs\runs\lean01\comparison.html before entering the step.
