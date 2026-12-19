# Lossmap: finding a lost instruction in hours of agent work

A failing test tells you that an agent got something wrong. It rarely tells you which of the thousands of decisions before it is worth revisiting. Lossmap proposes a place to look. It reads the whole history with SubQ Savant, connects an earlier instruction to a later failure, and gives a reviewer a concrete change to test.

**[Experiment evidence and redacted job receipts](evidence/README.md)** documents both benchmark campaigns, the completion audit, and the individual replay cases.

## A missing rule

Imagine asking a coding agent to tidy up a serializer. It can rename things inside the code, but it must keep the field names customers already use. Hours later, a compatibility test fails because one of those names changed. Searching for the failing name might find the last edit. It might not find the earlier handoff where a summary quietly stopped mentioning the rule.

Lossmap keeps three places in view: where the rule was given, where the record suggests it was lost, and where the damage appeared. **Retrieval** means searching the log for selected passages instead of reading it all. **Replay** means going back to an earlier checkpoint, giving the agent the missing information, and running the tests again. A plausible explanation and a successful replay are different kinds of evidence.

We asked three separate questions. We did not train an agent in these experiments.

## 1. Can it find an error when we know where it started?

We compared methods on the same **24 coding histories** with deliberately inserted faults. We knew the exact step for each fault. The methods either read the whole history with Savant, searched it for words and code names before asking Savant, or asked Savant to maintain a running summary. The diagnosis stage used Savant’s high-effort setting with an output budget of up to 65,536 tokens. The methods did not spend equal amounts.

| What counted as a hit in a history? | Read the whole history | Search for excerpts | Use a rolling summary |
| --- | ---: | ---: | ---: |
| Any proposed step was at most 3 steps from the known fault | **23 of 24 (95.8%)** | 2 of 24 (8.3%) | 0 of 24 |
| Any proposed step was exactly the known fault | **21 of 24 (87.5%)** | 2 of 24 (8.3%) | 0 of 24 |

The known fault only had to appear among the candidates. These are not first-choice success rates. The 24 cases cover four fault types; the table excludes six additional cases designed to favor keyword search and eight controls without an inserted fault. It shows an advantage over **this** search method on deliberately inserted failures, not that search cannot work.

**False alarms matter.** The whole-history method reported a problem on all eight of the controls without an inserted fault. Some source sessions already contained problems; a run with no *inserted* fault is not necessarily flawless. On a separate set of ten controls drawn from tasks marked solved, it still raised four alarms. An investigator could inspect those warnings. An automatic reward system should not treat them as confirmed mistakes.

## 2. Can it name the exact error in real histories?

[TRAIL](https://arxiv.org/abs/2505.08638) is a collection of real agent histories with human-labeled errors. In its longest group, **13 histories each exceeded one million estimated tokens**, with 108 error labels across them. We asked for both the exact recorded operation (a *span*) and the correct error category.

The whole-history method scored **0.6%**; the search method scored **0.0%**. For each history, the scorer calculated what fraction of its distinct labeled operation-and-category pairs the method found. It then averaged those 13 fractions. The 0.6% is not a count out of 108 and cannot be compared directly with 21 of 24 planted steps.

The difference matters: on a controlled example, a reviewer knows what kind of thing disappeared. In a real log, even an apparently plausible explanation can name the wrong operation. The real-run result does not support unattended diagnosis.

## 3. Does restoring the missing instruction change anything?

In a separate pilot, an agent worked in six small code repositories. It failed tests in five. We restarted those five cases at Lossmap’s suggested checkpoint and gave the agent the specific missing rule. Four of five then passed more hidden tests; one of five passed its entire test suite. Neither restarting at a random checkpoint nor restarting at the last checkpoint improved a hidden-test count in any of the five cases.

In the full recovery, a compatibility requirement about event field names and sorting had disappeared at step 14. Before the replay, the code passed two of three tests. After the rule was restored at that checkpoint, it passed all three. This was a live coding pilot, not one of the planted benchmark cases.

The comparison changed **two things**: where the agent restarted and what reminder it received. The random- and last-step alternatives received a generic reminder. We cannot say that the exact checkpoint made the difference on its own. A more telling next experiment would give every checkpoint the same recovered instruction.

## What this means for training AI agents

Reinforcement learning uses feedback on outcomes to change what an agent learns to do. A final pass or fail does not, on its own, show which earlier decision deserves credit. Lossmap offers candidates: a step a team can inspect, a rule it can restore, and a measured result it can keep or reject. A team should verify a candidate before using it as training data.

The strongest result here is finding deliberately dropped information. The hardest problems remain separating real losses from false alarms and diagnosing the exact error in messy runs. We measured no improvement in a trained model, no reduction in training cost, and no general guarantee that a repair will work.

[Machine-readable experiment summary](evidence/results.json)

[Try the offline example](README.md#try-it-without-an-api-key)
