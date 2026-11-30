# 5. AI workflow rules: session protocol, the Q&A protocol, gates and testing

Document owner: Olayinka Emmanuel
Depends on: CLAUDE.md, context/1 to 4
Read next: context/6-progress-tracker.md

---

## 1. Session protocol

| Step | Action | Output |
|---|---|---|
| 1 Load | Read CLAUDE.md, tracker section 1 and the unit you are on in units.md. Read other context sections as the unit needs. | You know the current task |
| 2 Select | Take the next unchecked task whose dependencies are done, or the one the owner named | One task ID |
| 3 Check for confusion | Run the Q&A check in section 2. If anything is unclear, ask before writing code | Answers, or "no questions" |
| 4 Announce | Task ID, acceptance criteria, files you will touch, risks, in 5 lines or fewer | Short plan |
| 5 Research | Read the files you will touch. For QNX APIs read the QNX 8.0 docs or headers in ~/qnx800/target/qnx/usr/include; do not guess signatures | Confirmed APIs |
| 6 Implement | Smallest change that meets the criteria, following context/4 | Code |
| 7 Verify | Run the gates in section 3; paste real output | Evidence |
| 8 Track | Tick the task, add a Change log row | Updated tracker |
| 9 Commit | Conventional Commit, no secrets staged | Commit hash |
| 10 Report | What changed, how it was verified, what is next, in 5 lines or fewer | Report to the owner |

Scope rules: one task per commit; no drive-by refactors; never touch ~/qnx800 or ~/bridle-vm unless the task says so; never install system packages without asking.

## 2. The Q&A protocol (ask before building when confused)

The project was redesigned. Old and new designs both live in docs/, and some details are not decided yet. Guessing wrong costs more than asking.

**Ask first when any of these is true:**
- Two sources disagree and CLAUDE.md Rule 1 does not settle it.
- The task needs a value, name, wording, file location or behaviour that no source gives.
- A choice is hard to undo (protocol fields, rule order, file layout, anything in the evidence table or video).
- The task is on the open questions list in the tracker (section 6).
- You would need to change context/1 to 5, limits.h, the rule order or the message formats.

**Do not ask (decide and note it) when:**
- It is a private detail inside one function or test.
- The choice is cheap to change later and does not show in the UI, protocol or evidence.

**How to ask.** Batch the questions in one message, numbered, each in this shape:

```text
Q1. <the question in one sentence>
    Why it matters: <what it blocks or changes>
    Options: A) ...  B) ...  C) ...
    My recommendation: A, because ...
    Sources I checked: <file and section>
```

At most 5 questions per batch. While you wait, do only work that the answers cannot change (tests for settled rules, scaffolding). After the owner answers, add each answer to the tracker's Decisions log with the date, then build.

**If the owner is away** (they said so, or a question has gone unanswered and the work is blocked): take the recommended option only if it is easy to undo, write it in the Decisions log as "provisional", and keep going. Never take a provisional decision on anything in the "ask first" list above that is hard to undo.

## 3. Verification gates

| Gate | Check | Required for |
|---|---|---|
| G1 Host C build | gcc build of validate.c, fk.c, vcheck with -Werror | any src/common change |
| G2 Rule tests | pytest tests/test_rules.py tests/test_fk.py | any src/common change |
| G3 QNX build | scripts/build.sh with qcc, -Werror | any src/ change |
| G4 Live check | scripts/deploy.sh, then the unit's live check (for example `echo "MOVE seq=1 j=0,45,-60,0 t=2000" > /dev/arm/cmd` and `cat /dev/arm/state`) | gate, sim, proxy, panel, watch changes |
| G5 Live attacks | pytest tests/test_attacks_live.py | milestones and C freeze |
| G6 Host tests | host/.venv/bin/pytest -q host/tests | host changes |
| G7 Web build and tests | cd web && bun run build && bun test | web changes |
| G8 Design check | Compare the screen with the matching board in docs/design/boards; check context/3 section 2 rules: sentence case, no mono outside raw lines and rule IDs, no new colours, rein only where allowed, 16 px minimum, targets 48 px | web UI changes |
| G9 Accessibility | Tab through, Space, Esc, 1 to 6; axe DevTools no serious issues; 200% zoom works | web UI changes |
| G10 Honesty | Search changed docs and UI strings for: certified, collision-free, guarantee, detects, learns, trains, recognises; sample numbers labelled "example run" | docs, README, UI copy |
| G11 Secrets | git status and git diff --cached show no .env, keys, images | every commit |

A task is not done if any applicable gate fails. If a gate cannot run (VM down), say so and mark the task [~], not [x].

## 4. Self-review checklist

- Does the gate still decide everything? Could the host or browser bypass it?
- Did I add a rule? Then rules.h, limits.h, attacks.yaml, a test, gateSentences.ts and the README rule table all change together.
- Did I touch the protocol? Then context/2 section 4, the C parser, qnx_link.py, ws types and tests change together, after the owner approved.
- Any allocation, recursion, unbounded loop or unchecked return in C?
- Any hardcoded key, model ID, port or path?
- Any UI string over eight words for a gate sentence, any capitals for emphasis, any em dash?

## 5. Error recovery

1. Read the whole error. For C, fix the first error only, then rebuild.
2. QNX deploy fails with "dest open ... Failure": the program is still running; slay it first.
3. "Connection refused" on 7001 or 7002: the program is not running in the VM, or the VM was started without forwards (use scripts/run.sh).
4. Two attempts at the same fix failed: stop, write what you tried, ask the owner (Q&A format).
5. Never "fix" a failing safety test by changing the expected result. Change the code, or ask.
6. If the build or VM is broken at the end of a session, leave a [!] note in the tracker with the exact error.

## 6. Prompt templates the owner can paste

**Start a unit**
```text
Read CLAUDE.md, context/6-progress-tracker.md section 1 and context/units.md unit U-XX.
Run the Q&A check first and ask me anything unclear in the Q&A format.
Then do the tasks in U-XX one at a time, running the gates and showing real output.
```

**Fix a failure**
```text
Here is the error: <paste>. Follow the error recovery steps in context/5 section 5.
Don't change any test expectations. Show the fix and the passing output.
```

**End of day**
```text
Update the tracker status snapshot, list what is done, blocked and next, and check today's
milestone against the cut list. Tell me if anything should be cut.
```

## 7. Who does what (solo project)

| Activity | Owner (Emmanuel) | Agent (Claude Code) |
|---|---|---|
| Scope, cut decisions, Q&A answers | Decides | Recommends |
| C, Python, TypeScript code and tests | Reviews, runs on the VM when needed | Writes, runs gates |
| VM build, SDP install, licences, API keys | Does | Never |
| Recording the video, voice-over | Does | Prepares the shot list and commands |
| README, Devpost text | Approves | Drafts, honesty gate G10 |
| Usability sessions (optional) | Runs | Prepares the script and log template |

## 8. Light usability check (optional, if time allows)

Two short sessions, ideally one person with limited hand mobility and one with low vision, 20 minutes each, with consent. Tasks: ask for the cup by voice; stop the arm; understand why a move was refused; switch to high contrast and large text. Record only what happened. Report in the README exactly as many sessions as really took place. If none happen, write "not yet tested with disabled users".
