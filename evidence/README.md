# Lossmap experiment evidence

This appendix is the audit trail behind the [plain-English report](../REPORT.md). It distinguishes jobs completed, results that scored, and what each comparison measures. It describes the historical experiment, not a new run of this repository.

- [Job receipts (CSV)](job-receipts.csv): **895 redacted Savant job rows** across two campaigns. The ledger retains the campaign, lane, method, stable case alias, sample number, schema status, number of model calls, aggregate token usage and elapsed time.
- [Archived metrics and provenance (JSON)](run-evidence.json): direct selections from the recorded audits and summaries, including both campaigns, subgroups, the six replay cases and the clean-control follow-up.

## What ran

The source snapshot is the pinned Git commit `1f5a9d0d1650f6d8133409b9170a1496fccc651d`. CSV rows come from the original JSONL receipts, not from reconstructing the headline statistics. Those receipts count completed jobs, not individual API calls; search and rolling summaries can call the model many times per job. The JSON exports the historical audit status as recorded, not a fresh independent attestation from the provider.

| Campaign | Savant job receipts | Schema-valid Savant jobs | Invalid or failed Savant jobs | Offline positional jobs | Total jobs with audit receipts | Reported model calls in the CSV |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| High-effort rerun | 447 | 426 | 21 | 184 | 631 | 1,766 |
| Frozen medium-effort run | 448 | 428 | 20 | 184 | 632 | 1,779 |

- **High rerun:** `high65k_short` accounts for 396 rows (376 valid, 20 invalid); `high65k_long` accounts for 51 (50 valid, 1 invalid). Job-start records span 2026-12-18 23:59:34 to 2026-12-19 03:50:09 UTC. Both lane status files report zero remaining.
- **Frozen medium:** 448 rows in `laneA`. Job-start records span 2026-12-18 07:28:08 to 11:01:11 UTC. The archive separately records three transient raw-API error rows and 45 successful, unreferenced raw call rows after interruptions. Those are not extra scored jobs or part of the CSV's final-job call totals.
- Both audits report zero missing job receipts and zero prompt-bundle hash mismatches. Audit completion does **not** mean every model output was valid or that the method met every performance criterion. Each campaign includes 13 repeated full-history real cases, marked `sample=1`; the summary accuracy table uses the initial sample. The extra frozen-medium Savant job was the per-step cost probe.
- The source records also preserve a single feasibility check on a real trace with 178 spans and **2,207,183 provider-reported input tokens**. One full-history request passed the smoke gate. This same smoke record appears in both source summaries; it is not two independent checks, and a smoke pass is not a real-run accuracy result.

## Comparison matrix

The full-history method sends the complete rendered run in one Savant request. Retrieval uses BM25 keyword ranking and symbol matches, with iterative excerpt selection. Rolling summaries process chunks, carry forward a summary, and diagnose from the summary. The offline positional heuristic makes no model request. The table places the final diagnosis effort and output-token cap alongside each experiment; retrieval planning and intermediate summarization use separate low-effort calls (4,096 and 8,000 output tokens respectively in the archived harness), not the final diagnosis cap.

| Campaign | Method | Final effort / output cap | Real jobs / histories scored | Real >1M exact location and category (histories) | Planted jobs / main faults | Planted within 3 / exact | Estimated input USD: real / planted |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| high | A: Full ordered history | high / 65,536 | 146 / 145 | 0.6% (13) | 38 / 24 | 23/24 / 21/24 | $4.4979 / $5.0024 |
| high | B: Keyword and code-symbol retrieval | high / 65,536 | 146 / 145 | 0.0% (13) | 38 / 24 | 2/24 / 2/24 | $1.1835 / $0.2717 |
| high | C: Rolling summary | high / 65,536 | 28 / 28 | 0.7% (13) | 38 / 24 | 0/24 / 0/24 | $2.7723 / $5.1269 |
| high | E: Offline positional heuristic | offline | 146 / 145 | 0.0% (13) | 38 / 24 | 4/24 / 0/24 | $0.0000 / $0.0000 |
| medium | A: Full ordered history | medium / 32,000 | 146 / 145 | 0.6% (13) | 38 / 24 | 19/24 / 17/24 | $4.6979 / $4.9475 |
| medium | B: Keyword and code-symbol retrieval | medium / 32,000 | 146 / 145 | 0.0% (13) | 38 / 24 | 2/24 / 2/24 | $1.1923 / $0.2575 |
| medium | C: Rolling summary | medium / 32,000 | 28 / 28 | 0.0% (13) | 38 / 24 | 0/24 / 0/24 | $2.7505 / $5.1222 |
| medium | D: Sampled per-step probes | low / 2,048 per probe | 1 / 1 | 0.0% (1) | — | — | $1.7698 / — |
| medium | E: Offline positional heuristic | offline | 146 / 145 | 0.0% (13) | 38 / 24 | 4/24 / 0/24 | $0.0000 / $0.0000 |

- **Planted denominator:** The 38 jobs per method cover 24 faults placed at known steps (four families), six separately scored search-friendly faults and eight controls without an inserted fault. The displayed comparison is on the same 24 known-step cases throughout. A case counts if **any** proposed loss step is close enough; it is not necessarily the top candidate. The JSON also records decisive-candidate and mechanism scores, case-family breakdowns, and clean controls.
- **Real denominator:** The >1M column shows the mean per-history fraction of exact span-ID and error-category matches, not a fraction of all 108 labels pooled together. There are 13 histories over that length in the main arms. Summary Arm C ran on a narrower 28-history set, and the per-step probe ran on a single history; their all-history metrics are not interchangeable with those of full-history or retrieval. In the high run, summary C was slightly above full-history A on the exact long-case metric (0.7% vs. 0.6% rounded). All arms were weak by that standard.
- **Earlier real-run diagnostic:** The frozen-medium report separately found a proposal within three spans of 38.0% of labeled errors using full history, versus 10.2% using retrieval, ignoring category. This is a neighborhood measure, not the official exact score in the table. The archive does not establish a matched high-effort version of that pair.
- **Configuration and cost:** The high rerun changed both reasoning effort and the final output cap relative to frozen medium. The table cannot isolate either change. Costs are the archive's estimates from recorded input and cache tokens at historical list rates; they exclude output charges and do not represent invoices. The methods did not use equal cost or context budgets. This is a comparison with these baselines, not a claim that all retrieval loses to full context or that the method lowers training costs.

## What did not hold

- The pre-set false-alarm criterion failed. Full-history Savant flagged all eight controls without a planted fault in both campaigns. A second run on 10 controls drawn from tasks marked solved flagged four; six matched fault cases accompanied that follow-up. “No inserted fault” does not mean the original session has no problems. Neither sample is a general false-positive estimate.
- The real-run exact number is low in both campaigns. Even where both repeated outputs were valid, exact span-and-category agreement in the high rerun was **36.1%** by set overlap on 12 paired histories. This is a repeatability measure, not accuracy.
- A valid JSON response can still be wrong. In the ledger, `schema_valid=1` records format acceptance, not a correct diagnosis. Do not count these flags as located faults.

## Separate executable replay pilot

The pilot logged 156 provider call receipts across six independent toy code repositories. Each failed baseline had three reruns: the suggested checkpoint with the specific missing instruction, a random checkpoint with a generic reminder, and the last checkpoint with a generic reminder. A baseline that already passed was not replayed.

| Case alias | Recorded steps | Compaction step | Initial suite | Suggested checkpoint; result | Random checkpoint; result | Last checkpoint; result |
| --- | ---: | ---: | --- | --- | --- | --- |
| R1 | 24 | 12 | fail | 12; fail | 14; fail | 23; fail |
| R2 | 28 | 14 | fail | 14; fail | 1; fail | 27; fail |
| R3 | 28 | 14 | fail | 14; pass | 20; fail | 27; fail |
| R4 | 26 | 14 | fail | 14; fail | 9; fail | 25; fail |
| R5 | 26 | 14 | fail | 14; fail | 9; fail | 25; fail |
| R6 | 24 | 14 | pass | not run | not run | not run |

One of five failed suites flipped to a full pass. The compatibility case (`R3`) went from **2 of 3** to **3 of 3**; those counts can be read from the recorded test outputs and are retained in the JSON. The follow-up report records four of five improving a hidden-test count, despite three still failing at least one test. Neither control improved that count. This experiment changed both the restart location and the injected reminder. It does not prove that the restart location alone caused improvement. It also did not train an agent or measure a training gain.

## Source records and redactions

All paths below are relative to the historical checkout. The Git blob IDs identify the original bytes at the pinned commit; these links are not assumed to be public. The exported rows can support checking the ledger's counts and reading the recorded results. They cannot independently rerun private traces or fully recompute each original prediction from scratch.

| Historical record | Git blob |
| --- | --- |
| `runs/lossmap/high_65k/RESULTS.md` | `a0028ec7447f5ab0c4d796f3e1f796c1db5f3cf5` |
| `runs/lossmap/RESULTS.md` | `f57321b85dbf9f5c1fe923ebb0ee9e3f9111af32` |
| `runs/lossmap/AUDIT.md` | `12e2c99ea580f12183ee6412a0c0c509e7ca1ed2` |
| `runs/lossmap/laneA/DONE.json` | `cc216e1d2db0f77c000557e37187fa4bddb8edde` |
| `runs/lossmap/laneA/STATUS.md` | `0dc652be12d94b8d8db9abb8d5262013aa7e651f` |
| `runs/lossmap/high_65k/short_lane/STATUS.md` | `1b3dc23eff7dfa617b4f1213d6a2aab4d2dc5604` |
| `runs/lossmap/high_65k/long_lane/STATUS.md` | `10e3f976b0cc327b0d256dc8f5185e6e6dcd8ef5` |
| `runs/lossmap/followup/FOLLOWUP_RESULTS.md` | `e206396469c24b5a4840772087da4e8ce951f92c` |
| `RUN_IN_PROGRESS.md` | `f8595e22e9b6c3d9296c7ec58581c28e92f87c0a` |
| `runs/lossmap/high_65k/summary.json` | `58e4e7450a7aab444d7111fc2b84b55afc20ae72` |
| `runs/lossmap/high_65k/audit_high_65k.json` | `38687f7b63ac6acd6a94f9a11caa36b05b1c9c71` |
| `runs/lossmap/high_65k/short_lane/receipts.jsonl` | `2c50e2f105430ed38a20f456fcc2c947c5bf7f37` |
| `runs/lossmap/high_65k/long_lane/receipts.jsonl` | `053e83761b13c7b1b48c2c6bb3cd37a9c3c0fe18` |
| `runs/lossmap/summary.json` | `e82bc34da644a51b9a739eb8caf4ec340b17eba5` |
| `runs/lossmap/laneB/audit_laneA.json` | `5508bd8f7377dee202dd7d0f933cc9547e58bf99` |
| `runs/lossmap/laneA/receipts.jsonl` | `b55a140707f422cb03d0fde1b0cb8bf0d637a3e9` |
| `runs/lossmap/followup/tier3_replay/tier3_summary.json` | `e995d27ce97b3879233170971bde313d4b8d4e2d` |
| `runs/lossmap/followup/tier3_replay/receipts.jsonl` | `180a585e162e928339c68a549bd1cc650b2a1021` |
| `runs/lossmap/followup/clean_controls/clean_followup_results.json` | `0add1c796dcc8d262abac2717d40ef5bb76cef56` |
| `runs/lossmap/followup/clean_controls/receipts.jsonl` | `76ea935c5be2b05bab97e7cd0f37d68ef6892142` |

Case aliases are assigned for comparison across methods without exposing source trace IDs. The CSV omits original job labels and per-job timestamps. The appendix omits third-party trace text, raw model output, prompts, injected reminder text, test code, environment paths, secrets and provider identifiers. The benchmark is an experiment archive, whereas the local example in this repo is synthetic.
