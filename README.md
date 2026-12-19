# Lossmap

Follow a requirement from the moment an AI agent receives it to the moment it disappears. Lossmap reads a complete agent history with **SubQ Savant**, proposes where the rule stopped being followed, and points to the later symptom. Treat the result as a lead to verify, not an automatic reward.

**[Read the plain-English report](REPORT.md)** for the experiment, the baseline that searched for excerpts, the replay that changed a test result, and the cases Lossmap could not diagnose. The [results file](evidence/results.json) contains the corresponding counts and metric definitions.

## Try it without an API key

From the repository root, with Python 3.10 or newer:

```sh
python -m lossmap demo
python -m lossmap render examples/trace.json
python -m lossmap check examples/trace.json examples/illustrative-prediction.json
python -m lossmap score examples/trace.json examples/illustrative-prediction.json examples/labels.json
```

The six-step fixture drops an external field-name requirement from a handoff. The deterministic demo runs three compatibility checks before and after restoring it. The checked-in prediction and labels are **handwritten examples**, not model output and not the research pilot. None of these commands sends data or uses an API key.

## Read your own run with Savant

Set `SUBQ_API_KEY` in your own environment; never put it in a trace or commit it. Check the rendered input locally first. Then, if you are authorized to share it with SubQ:

```sh
python -m lossmap inspect examples/trace.json --send-to-subq > prediction.json
python -m lossmap check examples/trace.json prediction.json
```

The default `full` method takes all numbered records in order and sends them in **one streaming request** to `subq-savant-1.4`. Savant produces a structured inventory of requirements and a list of candidate entry, loss and symptom steps. There is no hidden retrieval or chunking in that path. A truncated stream or invalid model result is an error, rather than an empty success. Pay attention to your provider's input limits and billing; the release makes no automatic retries.

Two alternative methods are available for comparison. `--method retrieval` uses an index of words and code symbols and can make several calls to refine its search before judging excerpts. `--method summary` carries a running summary through successive blocks and judges the final summary. All live methods can incur charges. Use `--effort low|medium|high` and `--max-tokens N` to set the final response budget.

Inputs may be a `{"steps": [...]}` history, a SWE-agent `trajectory`, or a TRAIL `spans` trace. Steps in the CLI are zero-based. The diagnosis schema is different for TRAIL: predictions cite existing span identifiers and error categories. The local checker tests structure and ranges, **not causality or the truth of a quote**.

## What is in the release

- `lossmap/`: the full-history reader, search and summary alternatives, Savant connection, trace renderer, output validators, scoring functions, and CLI.
- `examples/`: an original miniature compatibility trace and explicitly labeled reference output.
- `evidence/results.json` and [REPORT.md](REPORT.md): measured findings and limitations, including the failed false-alarm check.

The released renderer, analysis methods, validators and scoring logic come from the implementation used in the study. This package has **new release prompts**, its own API adapter, and an offline teaching example. It does not include deployment secrets, private histories, the frozen research prompts or the original experiment jobs. It can inspect an authorized trace and reproduce the local checks; it is not a bit-for-bit reproduction of the reported benchmark. No key was used for the release's offline tests.

## Verify locally

```sh
python -m unittest discover -s tests -v
```

The real-run benchmark and scoring convention come from [TRAIL](https://github.com/patronus-ai/trail-benchmark); its [license](THIRD_PARTY/TRAIL-LICENSE.txt) is included.
