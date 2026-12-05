# Standup Buddy: research summary and design notes

Context for continuing work on Standup Buddy. It's a desktop app (Python + tkinter) where a faux colleague, "Sam", asks questions at random times inside set windows during the day. Answers go to `journal/YYYY-Www.md`, and nagging thoughts go to `doubts.md`.

## What the app does now

- **Question kinds:** start, checkin, later, progress, wrapup, review, and mind ("what's in your head?").
- **Prompt construction:** each prompt is an optional opener, a question, and an optional line about someone relying on your part.
  - Templates use the `[a|b]` choice syntax and `{field}` placeholders such as plan, doing, later, task, neg_task, rated_doubt, top_doubt and mins_left.
  - A template whose field has no value is skipped.
  - The last 15 questions aren't reused.
- **Follow-ups**, at most one round per prompt:
  - a plan with no time in it → "When will you start, and what's the first step?"
  - a "not yet" answer → "What got in the way?" → "If that happens again, what will you do?"
- **Tasks** (`tasks.md`):
  - a line starting with `+` adds a task
  - "need to / don't forget to / should / try to" are stripped
  - an avoid-style task ("Stop checking Slack") gets "what will you do instead?", and the answer replaces the task
  - answering "yes/done" to a task question ticks the task off
- **Nagging thoughts.** Capture one with a `?` line, the "On my mind…" button, a mind prompt, or `buddy.py mind`. Then pick one treatment:
  - **Park until a time:** Sam brings it back then, and you mark it Sorted, Let it go, or Park again.
  - **Count:** keep a tally. At 3 or more, Sam asks whether it's worth booking ten minutes to deal with it.
  - **Rate:** how likely (0–10), how bad (0–10), and what you'd do if it happened. The end-of-day review asks what actually happened, and `doubts.md` keeps a "N of M came true" score.
  - **Note:** just write it down.
  - Any treatment can include an optional positive version: "what will you do instead?"
- **Natural breaks:** windows marked `on_break` wait for a pause in keyboard and mouse input (45 s by default, up to 15 minutes) before asking. Kick-off, wrap-up and review stay on the clock.
- **No guilt after a miss:** after a skipped or missed check-in, the next prompt opens with "No worries about earlier…".

## Research findings, strongest first

| Finding | Evidence | How it's used |
|---|---|---|
| If-then plans ("when X, I'll do Y") | d = 0.65 across 94 studies (Gollwitzer & Sheeran 2006); later meta-analyses find g ≈ 0.3 | Ask "when?" and "what's the first step?" |
| Monitoring progress helps, more so when written down or reported to someone | d = 0.40 across 138 studies (Harkin et al. 2016, *Psych Bulletin*) | Frequent check-ins, written answers, a "someone" to report to |
| Making a plan stops unfinished goals intruding on other work | Masicampo & Baumeister 2011, JPSP | "What's next, and when?" |
| Small wins are the biggest driver of a good workday; setbacks weigh more than equal wins | Amabile & Kramer, about 12,000 diary entries from 238 people | The review celebrates what got done |
| A short daily reflection improves performance, via self-efficacy | Di Stefano, Gino, Pisano & Staats, *Management Science* | Review: "What worked, and what would you do differently?" |
| Asking about an intention slightly raises follow-through | Question-behaviour effect, g ≈ 0.14 (Wood et al. 2016) | Asking at all helps a little |
| Point at what's done early on, at what's left near the end | Koo & Fishbach 2012, small-area hypothesis | To-date framing in the morning, to-go framing at wrap-up |
| People persist longer when a partner relies on them; a moderately stronger partner works best | Köhler effect, also seen with virtual partners; weaker over repeated sessions | Sam needs your part |
| Supportive wording beats controlling wording ("must/should") | SDT; PNAS 2022, 25,718 people in 89 countries | No "should"; obligation words stripped from tasks |
| WOOP / mental contrasting: wish, outcome, obstacle, plan | Oettingen; MCII g ≈ 0.34 | "What got in the way? Next time…" |
| Rewarding a return after a miss works best | Gym megastudy, 54 interventions (Milkman et al. 2021, *Nature*); experts couldn't predict the winners | No-guilt restart after a skip |
| Worry postponement (scheduled worry time) | Small effects across 7 RCTs (Dippel et al. 2024); McGowan & Behar 2013 | "Park it until…" |
| Naming or labelling a thought reduces its pull | Cognitive defusion (Masuda 2010); affect labelling (Lieberman) | Note it, count it |
| Rating a worry and then checking the outcome | CBT worry-outcome logging and reality testing | Rate it, then the end-of-day check |
| Identical reminders stop working; varied wording annoys less | NSF habituation paper; CSCW 2017; a charity study where a second reminder raised unsubscribes 76% | Varied templates, few prompts |
| Interruptions cost less at natural breaks | Iqbal & Bailey; Iqbal & Horvitz, CHI 2007 | Mid-day prompts wait for a pause in input |

### Weak or unproven

- **Body doubling:** almost no controlled studies; the broader idea of getting motivation from outside yourself is better supported.
- **The Matthews / Dominican "76% vs 43%" goals study:** never peer-reviewed.
- **Self-imposed deadlines** (Ariely & Wertenbroch 2002): part of it failed a 2026 replication.

### Coaching frameworks

- **Motivational interviewing:** open questions, reflecting back what the person said, and letting them argue for the change themselves.
- **GROW:** Goal → Reality → Options → Will ("what will you do, and when?").
- **Workplace coaching evidence:** δ = 0.36 across 17 studies (Jones, Woods & Guillaume 2016). Effects are larger on attitudes and feelings than on skills, and format and length made no difference.

## Ideas not built yet

- Optional LLM mode: Claude writes each question from the week's journal, with the templates as an offline fallback.
- A Friday weekly review that reads the week's journal and `doubts.md` back.
- Track skip and snooze rates, and send fewer prompts when they rise.
- Better break detection than an input pause: app switches, a meeting ending, a git commit.
- A tray icon showing the next check-in time.

## Key sources

- Harkin 2016: https://eprints.whiterose.ac.uk/id/eprint/87431/
- Implementation intentions: https://cancercontrol.cancer.gov/brp/research/constructs/implementation-intentions
- Masicampo & Baumeister: https://pubmed.ncbi.nlm.nih.gov/21688924/
- Di Stefano et al.: https://papers.ssrn.com/abstract=2414478
- Koo & Fishbach: https://ideas.repec.org/a/oup/jconrs/doi10.1086-663827.html
- Köhler effect review: https://pmc.ncbi.nlm.nih.gov/articles/PMC4991586
- Autonomy-supportive messaging (PNAS): https://centaur.reading.ac.uk/108743/8/pnas.2111091119.pdf
- Gym megastudy: https://www.cmu.edu/dietrich/news/news-stories/2021/megastudy-exercise.html
- Worry postponement meta-analysis: https://pmc.ncbi.nlm.nih.gov/articles/PMC11303915/
- Coaching meta-analysis: https://centaur.reading.ac.uk/74522/
- Reminder habituation: https://par.nsf.gov/servlets/purl/10176924
