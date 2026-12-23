# D1 · Gated support agent: the turn-level regulator

Decides the tone of one chat reply before any language model writes: a fixed safety reply,
support, one short check-in, or neutral. No board is needed yet.

> This is an engineering rule inspired by APGI. It is **not APGI v1.2**: it does not call
> `apgi_ref.core_step`, it works per conversation turn rather than on the core's 0.3 s scale, and
> its results say nothing about APGI. `POLICY-V0.json` is marked "engineering, not SSOT" and stays
> out of `common/manifests/` for that reason.

## Rule (first match wins)

1. Safety flag → `SAFETY`: a fixed, human-written reply. No gate, no budget.
2. Explicit request → `SUPPORT`: always honoured, costs no budget.
3. Gate open and distress cue ≥ 0.3 → `CHECK_IN`: one unsolicited acknowledgement, costs budget.
4. Otherwise → `NEUTRAL`.

The gate opens when leaky, precision-weighted evidence passes a threshold that rises as the
budget empties. Style is scored against the same user's earlier turns. The budget refills a little
every turn, whatever the user does.

## Run

```sh
python3 D1_gated_agent/d1_tests.py --mutations   # 18 tests, 10 deliberate faults; part of make check
python3 D1_gated_agent/replay.py                 # draft against D1 on synthetic conversations
```

## Replay, 500 seeds

`draft_baseline.py` is the original draft, kept for comparison only.

| Conversation | Measure | Draft | D1 |
| --- | --- | --- | --- |
| Terse coder, 30 turns | unsolicited support | 2.52 | 0 |
| Calm, then a terse burst | unsolicited support | 2.00 | 0 |
| Terse burst, distress cue wrongly 0.4 | unsolicited support | 2.00 | 2.70 |
| Calm, ambiguous request | requests honoured | 14% | 100% |
| Sustained distress, 24 turns | longest run without support | 15.9 turns | 3.0 turns |

The signals are made up and D1 reads a distress cue that the draft lacks, so this checks logic,
not usefulness.

## Known limits

- **The distress cue decides the outcome.** When it is wrong, D1 interrupts terse users more than
  the draft did. No extractor exists yet; the signals must come from the caller.
- **Mild or ambiguous distress can go unanswered.** With an unchanging style, a steady cue below
  about 0.5 never triggers a check-in, and high ambiguity raises that level (a steady 0.6 at
  ambiguity 1.0 gets none). An explicit request still works.
- Setting the safety flag and the request flag is the caller's job and is not implemented here.
- Constants are hand-set. After a deliberate change run `python3 D1_gated_agent/regulator.py --rehash`.

## Next steps

Feature extractor with held-out labelled turns, then a terminal agent on the board, then a
three-button panel over Bridge. Ratings by other people need ethics approval first.
[Evaluation and build plan](https://claude.ai/artifact/QeoRztuDPrN3uxqo5xhgz9).
