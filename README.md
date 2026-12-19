# Lossmap

**Find where hours of agent work went off track.**

**Designed for post-training long-horizon agents.**

Lossmap sends the complete, ordered history of a run to **SubQ Savant in one request**. It proposes where a requirement entered, where the agent may have lost it, and where the problem showed up.

- **Inspect a failed coding run.** Follow the cited steps from a failing test back to the original instruction and the handoff where the rule may have gone missing.
- **Test a targeted repair.** In your own agent environment, restore the rule at the suggested checkpoint and rerun the same checks. See which tests pass that failed before.
- **Decide what’s worth learning from.** Give a reviewer the original instruction, the suspected loss, and the replay result. Keep the examples a human can verify before using them in reinforcement learning (RL); discard diagnoses the evidence doesn’t support.

Lossmap proposes what to investigate. It is not a trainer, and a diagnosis is not an automatic reward label. The experiments did not measure training gains.

## Why read the whole run?

A coding agent is told to keep the field name `recordId`. Hours later, a compatibility test fails because the agent changed it to `id`. A search for `recordId` can find both the original instruction and the error, yet miss the handoff that stopped mentioning the rule. Savant sees the instruction, the intervening decisions, and the symptom in the same ordered history. Lossmap asks it to cite the steps that connect them.

## What the experiments found

- **Planted faults:** On the same 24 histories, full-history Savant proposed a step within three steps of the known loss in **23 of 24** cases, versus **2 of 24** for the tested keyword-and-symbol search baseline. It hit the exact step in **21 of 24**. These results credit any proposed candidate. The methods were not matched for API cost.
- **Real histories:** Finding both the exact operation and the right error category averaged **0.6%** over 13 TRAIL histories longer than one million estimated tokens each. The full-history method also flagged all eight controls without a planted fault; some source runs already contained problems.
- **Replay pilot:** Restoring a specific instruction at the suggested checkpoint improved hidden-test results in **4 of 5** failing cases; one passed its full suite. The pilot changed both the checkpoint and the reminder, so it cannot isolate the effect of where the run resumed. It did not measure training gains.

[Read the plain-English report](REPORT.md) | [View the benchmark counts and metric definitions](evidence/results.json)

## Try it without an API key

From the repository root with Python 3.10 or newer:

```sh
python -m lossmap demo
```

The demo runs three compatibility checks with and without the field-name rule. With the rule restored, **2 of 3 becomes 3 of 3**. This is a deterministic teaching example, not a Savant response or a replay of the measured pilot. It needs no network or extra Python packages.

To see the numbered history, validate the sample diagnosis, or score it against the sample labels:

```sh
python -m lossmap render examples/trace.json
python -m lossmap check examples/trace.json examples/illustrative-prediction.json
python -m lossmap score examples/trace.json examples/illustrative-prediction.json examples/labels.json
```

## Inspect a run with Savant

Set `SUBQ_API_KEY` in your environment. Never put the key in a trace or commit it. Render your trace first to review the exact text the model will see. Only opt in to sending a trace you’re authorized to share with SubQ:

```sh
python -m lossmap render examples/trace.json
python -m lossmap inspect examples/trace.json --send-to-subq > prediction.json
python -m lossmap check examples/trace.json prediction.json
```

Substitute your own file for `examples/trace.json`. Inputs can be JSON with a `steps` array, a SWE-agent `trajectory`, or a TRAIL trace with `spans`. Step numbers start at zero; TRAIL reports use span IDs.

The default, `--method full`, sends the complete rendered history in one streaming request to `subq-savant-1.4`. It does not retrieve, sample, or summarize the input. For comparison, `--method retrieval` searches for excerpts and can make several requests, while `--method summary` builds a rolling summary. Use `--effort` to set the final diagnosis’s reasoning effort and `--max-tokens` to cap its output. Live calls can incur charges and are not retried automatically.

The checker validates the JSON, step ranges, and span IDs where applicable. It does not verify quotes or replay your agent.

## Release scope

This repository includes the inspection and scoring code, a synthetic example, the report, and aggregate results. It uses the study’s core methods with standalone prompts and an API adapter. It does not ship the original histories or frozen benchmark jobs, so the offline demo is not a rerun of the study. The real-run benchmark and scoring convention come from [TRAIL](https://github.com/patronus-ai/trail-benchmark); see its [license](THIRD_PARTY/TRAIL-LICENSE.txt).

Run the offline test suite:

```sh
python -m unittest discover -s tests -v
```
