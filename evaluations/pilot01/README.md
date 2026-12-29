# Noakhailla pilot01 results

**[Completed agent handoff and all 145 answers](RESULT_HANDOFF.md)** · [Exact results in JSON](diagnostics.json) · [Metrics](metrics.json)

## Give the results to another agent

Attach **RESULT_HANDOFF.md**. It contains the completed assessment, verified arithmetic, function test results, individual turn findings and full diagnostic transcripts.

> Use the attached handoff as the completed pilot01 evaluation. No checkpoint is approved. Step 70 is the first candidate for further testing. Batch 89 remains sealed.

The original [independent review prompt](chatgpt-all.md) remains available for a second opinion.

For shorter reviews, open [Base](chatgpt-base.md), [35](chatgpt-35.md), [70](chatgpt-70.md), [106](chatgpt-106.md) or [141](chatgpt-141.md) and copy the complete file into ChatGPT. Each includes all 29 turns for one model. The [24 individual scenario prompts](scenarios/) each include all five models and the applicable follow-ups.

## Measured results

Each model received 24 independent scenarios containing a total of 29 user turns. The same settings and per-turn seeds were used. Each model retained its own preceding answers in multi-turn scenarios. The table reports assistant-only loss and perplexity measured on the validation split after loading each model. The generation statistics use the diagnostic responses.

| Model | Loss | Perplexity | Repeated trigrams | Replies with heda | Context matches | Capability matches |
|---|---:|---:|---:|---:|---:|---:|
| Base | 6.0692 | 432.32 | 5.60% | 0/29 | 1/3 | 5/5 |
| Step 35 | 4.4687 | 87.25 | 3.05% | 2/29 | 2/3 | 3/5 |
| Step 70 | 4.0465 | 57.20 | 1.81% | 4/29 | 3/3 | 4/5 |
| Step 106 | 3.8819 | 48.51 | 10.61% | 3/29 | 3/3 | 3/5 |
| Step 141 | 3.8576 | 47.35 | 20.50% | 1/29 | 3/3 | 2/5 |

The smoke run completed three optimizer steps and recorded validation loss 5.7483. The pilot completed 141 updates and peaked at 2.53 GiB of PyTorch-allocated GPU memory. There are no generated answers for smoke testing. Training-time metrics and fresh evaluation metrics are listed separately in metrics.json.

## Interpretation

**Step 70 is the first candidate to inspect. No checkpoint is approved for deployment.** It had the lowest diagnostic trigram repetition and recalled all three checked context values. It still produced incoherent dialect responses, incorrect programming answers and repetition in the separate greedy validation probes. A native speaker should review the language.

- [Scenario 8](scenarios/08.md) illustrates a false positive. Step 70 included 42 in a long list of multiples without completing the reasoning. The automated check counted a hit.
- [Scenario 10](scenarios/10.md) asks about a Python expression that returns 36. Step 70 said 20. Inspect [scenario 9](scenarios/09.md) for another programming regression.
- [Scenario 20](scenarios/20.md) contains four uses of heda in one step 35 response. [Scenario 24](scenarios/24.md) contains five in one step 106 response. The final checkpoint used heda less often but looped on other words in [scenario 5](scenarios/05.md).
- [Scenario 19](scenarios/19.md) tests a correction. A number appearing in a response does not prove the model explained it correctly.

These checks are small, single-seed observations. They cannot establish language proficiency or overall accuracy. The held-out Batch 89 has not been evaluated.

## Regeneration

From the project directory with the original local artifacts available, run `python export_review.py --run pilot01 --smoke-run smoke01`. The script validates model identities and diagnostic histories. The combined file with private validation examples stays under the ignored reports directory. Raw data, NK samples, model weights and reviewer sheets are excluded from the repository.
