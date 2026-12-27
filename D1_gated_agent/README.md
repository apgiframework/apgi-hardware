# D1 · Gated support agent

Decides the tone of one chat reply before any language model writes: a fixed safety reply,
support, one short check-in, or neutral. `agent.py` is the chat program; it runs on the UNO Q or a
laptop.

> This is an engineering rule inspired by APGI. It is **not APGI v1.2**: it does not call
> `apgi_ref.core_step`, it works per conversation turn rather than on the core's 0.3 s scale, and
> its results say nothing about APGI. `POLICY-V0.json` is marked "engineering, not SSOT" and stays
> out of `common/manifests/` for that reason.

## Rule (first match wins)

1. Safety flag → `SAFETY`: a fixed reply that no model writes. No gate, no budget.
2. Explicit request → `SUPPORT`: always honoured, costs no budget.
3. Gate open and distress cue ≥ 0.3 → `CHECK_IN`: one unsolicited acknowledgement, costs budget.
4. Otherwise → `NEUTRAL`.

The gate opens when leaky, precision-weighted evidence passes a threshold that rises as the
budget empties. Style is scored against the same user's earlier turns. The budget refills a little
every turn, whatever the user does.

## Run

```sh
python3 D1_gated_agent/agent.py                  # chat; needs a model server for ordinary answers
python3 D1_gated_agent/d1_agent_tests.py         # chat program against a fake model; part of make check
python3 D1_gated_agent/pipeline.py               # type messages, see the decision; stores nothing
python3 D1_gated_agent/d1_tests.py --mutations   # tests and 10 deliberate faults; part of make check
python3 D1_gated_agent/replay.py                 # draft against D1 on synthetic conversations
```

## Terminal agent

| Decision | What you see | What the model gets |
| --- | --- | --- |
| `SAFETY` | fixed text from `replies.py` | nothing |
| `SUPPORT` | fixed text, then an answer if you also asked something | only the question |
| `CHECK_IN` (off by default) | fixed text, then the answer | the message |
| `NEUTRAL` | the answer | the message |

The model also gets up to three earlier exchanges, held in memory only. Without a model, support and
safety replies still work. `/support` asks for support in any language, `/wrong` marks the last
decision as wrong, `/quit` ends.

**On the board:** in App Lab, run an app that uses the LLM Brick. App Lab's llama.cpp server
[listens on port 9999](https://raspberry.tips/en/arduino/arduino-uno-q-local-ai-chatbot), which is
the default here. Then, in a second terminal on the board, run `agent.py`. A published test of
Qwen 3.5 0.8B on a 4 GB UNO Q [measured about 4.4 tokens/s](https://mischianti.org/arduino-uno-q-a-local-ai-agent-that-drives-the-hardware/),
so answers are capped at 120 tokens. **On a laptop:** start `llama-server -m MODEL.gguf --port 9999`.
A server on another computer is refused unless you pass `--allow-remote`.

**Log:** `data/private/logs/`, ignored by git and readable only by you. It holds signals, rule names,
decisions, timings and free memory, never what you or the model wrote. It still shows *when* a
distress or safety rule matched, so treat it as private. `--no-log` turns it off.
`agent.py --replay LOG` re-decides every turn from the logged signals and exits 1 on any difference.
It cannot re-run the text rules, because the text is not kept.

The reply delay runs from the end of the displayed answer to the first key press. Keys pressed while
an answer is still appearing give no delay signal.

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

## Text extractor

`extractor.py` reads one English message with fixed rules: no model, no download. It removes pasted
code, quotes and error output first, and logs the names of the rules that matched, never the text.

**The distress cue is not good enough yet.** The limits were set before scoring. Rules-1 was scored
on sample 1, its misses shaped rules-2, and rules-2 was scored once on fresh sample 2:

| Measure (cue counts at 0.3) | Limit | Rules-1, sample 1 | Rules-2, sample 2 |
| --- | --- | --- | --- |
| False distress cue, no own distress | at most 5% | 5/178 = 2.8% | **10/147 = 6.8%, fails** |
| Own distress found | at least 50% | **6/22 = 27%, fails** | **7/23 = 30%, fails** |
| False distress cue, GoEmotions "neutral" | at most 3% | 2/1606 = 0.1% | 8/1606 = 0.5% |
| False support request, Banking77 | at most 0.5% | 0/3080 | 0/3080 |
| Safety flag, Banking77 | at most 0.5% | 0/3080 | 0/3080 |

So **unsolicited check-ins are off by default**; the pipeline logs them as withheld. Most misses
state a hardship without a feeling word. A word-frequency classifier trained on GoEmotions found
18 to 23% of sample 1's cases at a 5% false rate, no better than the rules.

What these numbers do not show:

- The samples are Reddit comments, not chats with an assistant. Claude labelled them, not a person;
  sample 2 holds only first-person comments with a negative label, a harder mix than sample 1.
- How many real support requests or safety messages are *missed* is unmeasured. The cases in
  `data/cases.tsv` were written alongside the rules. The safety list is a tripwire, not a crisis detector.

```sh
sh tools/fetch_d1_data.sh && python3 D1_gated_agent/extractor_eval.py public   # exits 1 while a limit fails
```

To test on your own messages, export your chats from Claude or ChatGPT and run:

```sh
python3 D1_gated_agent/pick_messages.py ~/Downloads/EXPORT.zip
python3 D1_gated_agent/label_turns.py D1_gated_agent/data/private/messages.txt
python3 D1_gated_agent/label_turns.py --score
```

Both files stay in `data/private/`, which git ignores. Label what you felt when you wrote the message, not
what it looks like. Half of the picked messages are first-person ones, so the false-alarm rate is for that mix,
not for all your messages.

Data: [GoEmotions](https://github.com/google-research/google-research/tree/master/goemotions) and
[Banking77](https://github.com/PolyAI-LDN/task-specific-datasets), both CC BY 4.0, fetched and never
committed; only comment ids and labels are stored here.

## Known limits

- **The distress cue decides the outcome.** When it is wrong, D1 interrupts terse users more than
  the draft did.
- **Mild or ambiguous distress can go unanswered.** With an unchanging style, a steady cue below
  about 0.5 never triggers a check-in, and high ambiguity raises that level (a steady 0.6 at
  ambiguity 1.0 gets none). An explicit request still works.
- English only. Other scripts are marked `unsupported_language` and give no distress, request or safety signal.
- **Not yet run on the board or with a real model.** The tests use a fake server.
- **The fixed texts need review.** Claude drafted them. A clinician or crisis-line professional should
  check the safety reply before anyone other than the developer uses the agent.
- A safety message that the rules miss goes to the model like any other. The prompt tells the model not
  to give crisis advice, but nothing checks what it writes.
- After a support reply, a follow-up with no request in it is `NEUTRAL`, so its answer can feel cold.
- Constants are hand-set. After a deliberate change run `python3 D1_gated_agent/regulator.py --rehash`.

## Next steps

First board run: memory, speed and `--replay` on its log. Then a three-button panel over Bridge.
Check-ins wait for a better distress cue. Ratings by other people need ethics approval first.
[Evaluation and build plan](https://claude.ai/artifact/QeoRztuDPrN3uxqo5xhgz9).
