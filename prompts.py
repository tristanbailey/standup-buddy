"""Prompt bank, follow-ups and wording helpers.

Every prompt is built from three parts, each picked at random:

    [opener]  +  question  +  [stakes]

Templates use a tiny grammar so one line yields many phrasings:

    [a|b|c]      pick one alternative at random (may be nested)
    {field}      fill from context (see FIELDS below)

A template that mentions a field the context doesn't have (e.g. {plan}
before you've said what the plan is) is skipped, so Sam only "remembers"
things you actually said.

Why the questions are shaped the way they are (see README "Research"):
  * "when / first step" questions turn intentions into if-then plans.
  * Early in the day Sam points at what's already moving; late in the day
    at what's left (Koo & Fishbach's small-area effect).
  * Sam needs your part ("I'm waiting on your bit") rather than telling you
    what you should do: supportive, not controlling, wording.
  * After a miss, Sam welcomes you back without guilt.
"""

from __future__ import annotations

import random
import re
import string

FIELDS = """name boss stakeholder project day mins_left plan doing later task
neg_task rated_doubt likely top_doubt top_count""".split()

# Fields that refer to something you said or wrote: templates using them are
# picked more often, because they make Sam feel like they're paying attention.
MEMORY_FIELDS = {"plan", "doing", "later", "task", "neg_task", "rated_doubt", "top_doubt"}

# ---------------------------------------------------------------------------
# Questions, grouped by kind. Kinds map to the schedule windows in config.toml.
# ---------------------------------------------------------------------------

QUESTIONS: dict[str, list[str]] = {
    # First thing: get a commitment, with a when and a first step.
    "start": [
        "What's the [one thing|main thing|big one] you want [done|landed|shipped] by end of day? When will you start on it?",
        "What are you [picking up|tackling|starting with] this morning, and what's the [very first|first concrete] step?",
        "If today only went one way, what would you [want to have finished|be able to show me] by [five|close of play|the end of the day]?",
        "What's on [your plate|the list] today? Give me the [short|rough] version, and what goes first.",
        "How are you going to [split|carve up] today? What [gets your best hours|goes first], and when?",
        "What's already [moving|in motion] from yesterday that you can build on?",
        "Anything [in your way|you're waiting on] before you [can get going|start]? And what's the first [real|concrete] task?",
        "I've got [{task}|a few things] [on my radar|on my list] for you. What are you [committing to|aiming at] today, and when will you [start|get to it]?",
        "{neg_task} is written as something to avoid. What will you [actually do|do instead] today?",
    ],
    # Mid-session pulse: what are you doing right now?
    "checkin": [
        "What are you [working on|in the middle of|focused on] [right now|at the moment]?",
        "Quick [pulse|check|one]: what's [on your screen|in front of you] [right now|just now]?",
        "How's it going? What [have you got open|are you deep in]?",
        "[Where are you at|What's the status]? [Just|Only] a line is fine.",
        "What did the last [half hour|hour or so|stretch] [go on|get spent on]?",
        "Are you still on {doing}, or has something [else|new] [pulled you away|taken over]?",
        "Is what you're doing now [moving|getting you closer to] {plan}? [How|In what way]?",
        "How's {doing} [coming along|going]? [Nearly there|Stuck anywhere]?",
        "If I [walked over|looked over your shoulder] right now, what would I see you [doing|working on]?",
        "What have you [already|] [got moving|made progress on] [this morning|so far] that I can [tell {stakeholder} about|mention]?",
    ],
    # What's next / later: name it and give it a time.
    "later": [
        "What [needs to happen|do you need to do] [later today|this afternoon|after this]? When will you [start|pick it up]?",
        "What's [next up|the next thing] once you're [done with|past] {doing}? When will you [start|get to] it?",
        "When are you going to [get to|fit in] {task}? [Today|Tomorrow|This week]? What's the first step?",
        "What [have you been putting off|keeps slipping] that we [could|can] [pin a time on|schedule]?",
        "What's the [one|single] thing you [need|want] to [remember|not drop] for later? When will you do it?",
        "How [are you planning to|will you] [use|spend] the [rest of the day|next couple of hours]?",
        "Anything [you need from someone else|you're waiting on] before you can [move on|do the next bit]? When will you [chase it|follow up]?",
        "How would you put {neg_task} as something you'll [do|get done], not something to avoid?",
    ],
    # Accountability: did the thing get finished?
    "progress": [
        "[This morning|Earlier] you said {plan}. [How's that going|Where are you with that|Is that done]?",
        "Did {task} [get finished|get done|land]? If not, [what's left|what's in the way]?",
        "What have you [actually|properly] finished since we last spoke?",
        "[Honest answer|Be straight with me]: are you on track for today, ahead, or behind? [What would you change|What needs to give]?",
        "Of what you planned, what's [done|ticked off], and what's [at risk|wobbling]?",
        "You mentioned {later}. Has that [happened|started] yet? When will it?",
        "What's the [smallest|next] [step|chunk] you could finish in the next [30 minutes|half hour|hour]?",
        "How [close|far] is {doing} from [done|finished|something I can look at]?",
    ],
    # End-of-day push: what's left, close things out.
    "wrapup": [
        "About {mins_left} minutes [left|to go] today. What's [left|still open] that you can [close out|finish|get over the line]?",
        "[Clock's ticking|Home stretch|Last push]. What's the [one thing|last thing] you can [finish|ship] in the next {mins_left} minutes?",
        "Can {plan} [still|realistically] get done today? If not, what's the [cut-down|smallest useful] version you could [finish|send me] now?",
        "[Let's land something|Let's not leave things half done]. What's left [to finish|to wrap up] before you [stop|log off]?",
        "Is {task} [going to make it|finishable] today, or should we [move it|push it] to tomorrow?",
        "What's left between you and [a finished day|calling it done]? Just the [remaining|last] bits.",
        "What's [half-done|open] that you could [tidy up|close off] [quickly|in a few minutes] before the end of the day?",
    ],
    # End of day: celebrate, reflect, reality-check the day's worries.
    "review": [
        "What did you [achieve|get done|finish] today? [Brag a little|Don't undersell it].",
        "[Before you go|Wrapping up]: what [went well|got done] today, and what's [carrying over|rolling to tomorrow]?",
        "What can I [tell {stakeholder}|put in the update] about today?",
        "What's the [first thing|one thing] you'll [pick up|do] tomorrow [morning|]?",
        "How did today [compare to|stack up against] {plan}?",
        "What [moved forward|got better] today because of you?",
        "What worked today, and what would you do [differently|another way] tomorrow?",
        "What did you learn today that [makes tomorrow easier|you'd tell yourself this morning]?",
        "Earlier you rated {rated_doubt} as {likely}/10 likely. What actually happened?",
        "[Quick reality check|One more thing]: {rated_doubt}. Did it [happen|come true]? How bad was it really?",
    ],
    # End of the week: the summary above is read back first (buddy.week_summary).
    "weekly": [
        "Looking back at the week, what are you [proudest of|most pleased with], and what's one thing you'd do differently next week?",
        "What moved forward this week because of you? And what's the [first thing|one thing] to set up for Monday, and when?",
        "Which [day|moment] this week went best, and what made it work? How could you get more of that next week?",
        "What [carried over|slipped] this week, and is it still worth doing? If so, when will it happen next week?",
        "[If you were telling {stakeholder}|For the weekly update], what were the [wins|highlights] this week?",
    ],
    # What's taking up space in your head?
    "mind": [
        "What's [taking up space|rattling around] in your head [right now|at the moment]?",
        "Anything [nagging at you|bugging you] that's not on the task list?",
        "What's the thought that keeps [pulling you away|interrupting you] today?",
        "Is there a [worry|doubt] [sitting in the background|getting in the way] of the work right now?",
        "What's [making this harder|slowing you down] that isn't the work itself?",
        "{top_doubt} has come up {top_count} times now. Is it worth [booking ten minutes|setting aside some time] to deal with it properly?",
    ],
}

# Follow-up questions, asked in the same popup after certain answers.
FOLLOWUPS: dict[str, list[str]] = {
    # After a plan with no time in it: make it an if-then plan.
    "when": [
        "When [exactly|roughly] will you start, and what's the first thing you'll [open|do]?",
        "Nice. [What time|When] are you [starting|kicking that off], and what's [step one|the first step]?",
        "Give it a when: \"[When|After] ___, I'll ___.\"",
    ],
    # After a "not yet": find the obstacle (WOOP).
    "obstacle": [
        "No problem. What [got in the way|held it up]?",
        "[Fair enough|That happens]. What's [the main thing|the thing] in the way?",
        "What [slowed it down|stopped it] today: the work, [something else|other people], or something in your head?",
    ],
    # After the obstacle: make a plan for it.
    "ifthen": [
        "If that [comes up|happens] again, what will you do?",
        "What's your [move|plan] next time that [shows up|gets in the way]?",
    ],
    # Turn a negatively-phrased task into an action.
    "reword": [
        "{task_text} is about what not to do. What will you do instead?",
        "How would you put {task_text} as something you'll do?",
    ],
}

# Optional first sentence. Kept short so the question stays the focus.
OPENERS: dict[str, list[str]] = {
    "any": [
        "Hey{comma_name}.", "Hi{comma_name}.", "Quick one{comma_name}.",
        "[Got a sec|Got a minute]{comma_name}?", "Checking in.",
    ],
    "start": ["Morning{comma_name}!", "[Happy|Good] {day}{comma_name}.", "Right, new day."],
    "wrapup": ["[Nearly|Almost] [time|there]{comma_name}.", "Heads up: the day's nearly done."],
    "review": ["[Nice work today|That's a wrap]{comma_name}.", "[Before you shut the laptop|Before you head off]..."],
    "mind": ["[Different kind of question|Not about the work]{comma_name}.", "Hey{comma_name}."],
    # After a skipped or missed check-in: no guilt, just restart.
    "returning": [
        "[No worries about earlier|Missed you earlier, no problem]{comma_name}.",
        "[Fresh start|Clean slate] from here.",
        "Let's [pick it back up|get going again].",
    ],
}

# Optional last sentence: someone is relying on your part.
STAKES: dict[str, list[str]] = {
    "any": [
        "I'm [pulling together|writing] the update for {stakeholder} [later|this afternoon].",
        "{stakeholder} [asked me|was asking] how {project} is going.",
        "Your bit is [the part I'm waiting on|what the next step hangs on].",
        "[Just|Only] want to keep {project} moving.",
        "I [need to|have to] [plan|line up] what I'm doing around it.",
    ],
    "wrapup": [
        "I [promised|told] {stakeholder} something by end of day.",
        "I'd [love|like] to [show|send] {stakeholder} something [tonight|before tomorrow].",
        "[Tomorrow|Tomorrow's work] [is easier|goes better] if this lands today.",
    ],
    "review": [
        "[It all goes in|I'll put it in] the weekly notes.",
        "{stakeholder} [will want to|likes to] hear about [progress|wins].",
    ],
}

# ---------------------------------------------------------------------------
# Weekend: personal tasks, said as a friend rather than a colleague. Same kinds
# and fields, so follow-ups, tasks and thoughts work the same way, but nothing
# about {stakeholder} or {project}, and rest counts as a good use of the day.
# ---------------------------------------------------------------------------

WEEKEND_QUESTIONS: dict[str, list[str]] = {
    "start": [
        "What would make today feel [like a good one|well spent]? [One thing|Just one] is plenty.",
        "Anything [personal|around the house|for yourself] you'd like to [get done|sort] today? When [might you|will you] do it?",
        "What's the [one|main] [errand|job|thing] you'd [like|love] to have [off your plate|done] by tonight? What's the first step?",
        "What's the plan for today: [jobs, rest, people|a bit of everything|mostly rest]? What comes first?",
        "Is there [something you've been putting off|a little job that keeps nagging] that [fits|could fit] today? When?",
        "What would you like [time for|to make room for] today that isn't work?",
        "{task} is [still|] on your list. Is today a good day for it, or [another time|not this weekend]?",
        "{neg_task} is written as something to avoid. What will you do instead?",
    ],
    "checkin": [
        "How's the day [going|shaping up] so far?",
        "What are you [up to|doing] [right now|at the moment]?",
        "[Getting some rest in|Doing something you enjoy] today? What's been [good|the best bit] so far?",
        "Still on {doing}, or have you [moved on|switched to something else]?",
    ],
    "later": [
        "Anything [later today|this afternoon|this evening] you'd like to [fit in|get to]? When?",
        "When will you [get to|fit in] {task}? [Today|Tomorrow|Some time next week]?",
        "What's [next|after this], and roughly when?",
        "Anything you'd like ready for [the week ahead|Monday]? When will you [do it|sort it]?",
    ],
    "progress": [
        "This morning you [mentioned|said] {plan}. How's [that going|it looking]?",
        "Did {task} [get done|happen]? [No pressure|Either is fine] if not.",
        "What have you [done|got through] today [so far|], [big or small|including the small stuff]?",
        "How's {doing} [going|coming along]?",
        "Is there a [small|quick] [job|thing] you could [finish|do] in the next [half hour|hour] that would feel good to [tick off|have done]?",
    ],
    "wrapup": [
        "[The day's|Today's] [winding down|nearly over]. Anything [small|quick] you'd like to [finish|do] before you [stop|switch off]?",
        "About {mins_left} minutes until [the evening|you planned to stop]. Anything [left|open] you'd like to [wrap up|let go of for today]?",
        "Is {task} [happening|going to happen] today, or [shall we|would you rather] [move it|leave it for another day]?",
    ],
    "review": [
        "What [did you do|happened] today that you [enjoyed|liked]?",
        "What did you get done today, [big or small|including the little things]?",
        "Did you get [some rest|time for yourself] today? What [helped|made room for it]?",
        "How did today [compare to|match] {plan}?",
        "Anything you'd [like|want] to do [differently|the same] next weekend?",
        "What's [one thing|the first thing] you'd like to [carry into|remember for] the week ahead?",
        "Earlier you rated {rated_doubt} as {likely}/10 likely. What actually happened?",
    ],
    "weekly": [
        "How was the weekend? What would you like more of next time?",
        "What did you [enjoy|get done] this weekend, big or small? Anything you'd like ready for the week ahead?",
        "Did the weekend [give you some rest|feel like a break]? What [helped|got in the way]?",
    ],
    "mind": [
        "What's [on your mind|rattling around in your head] [today|right now]?",
        "Anything [nagging at you|in the background] that's getting in the way of [switching off|relaxing]?",
        "Is [work|the week ahead] [creeping in|on your mind]? What would help you [park it|set it aside] until Monday?",
        "{top_doubt} has come up {top_count} times now. Is it worth [setting aside ten minutes|a quick plan] to deal with it?",
    ],
}

WEEKEND_OPENERS: dict[str, list[str]] = {
    "any": ["Hey{comma_name}.", "Hi{comma_name}.", "Quick one{comma_name}."],
    "start": ["Morning{comma_name}.", "Happy {day}{comma_name}.", "[Weekend|{day}] check-in, short and sweet."],
    "wrapup": ["[Evening's|The evening's] [coming|nearly here]{comma_name}."],
    "review": ["[Nice day|That's the day]{comma_name}.", "Before you [switch off|relax for the evening]..."],
    "mind": ["Not about jobs this time{comma_name}.", "Hey{comma_name}."],
    "returning": OPENERS["returning"],
}

# No one is waiting on weekend jobs, so the last line is about you, used rarely.
WEEKEND_STAKES: dict[str, list[str]] = {
    "any": ["[No pressure|No rush], it's the weekend.", "Rest counts too."],
    "wrapup": ["[Monday|The week] [starts easier|goes better] with less hanging over you."],
}

BANKS = {
    "work": (QUESTIONS, OPENERS, STAKES),
    "weekend": (WEEKEND_QUESTIONS, WEEKEND_OPENERS, WEEKEND_STAKES),
}

_CHOICE = re.compile(r"\[([^\[\]]*)\]")


def expand(template: str, rng: random.Random) -> str:
    """Resolve [a|b|c] choices, innermost first, so nesting works."""
    while True:
        new = _CHOICE.sub(lambda m: rng.choice(m.group(1).split("|")), template)
        if new == template:
            return new
        template = new


def fields_in(template: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(template) if f}


def usable(template: str, ctx: dict) -> bool:
    return all(ctx.get(f) not in (None, "") for f in fields_in(template))


def _pick(pool: list[str], ctx: dict, rng: random.Random, avoid: set[str]) -> str | None:
    options = [t for t in pool if usable(t, ctx)]
    fresh = [t for t in options if t not in avoid]
    choices = fresh or options
    if not choices:
        return None
    weights = [3 if fields_in(t) & MEMORY_FIELDS else 1 for t in choices]
    return rng.choices(choices, weights=weights)[0]


def render(template: str, ctx: dict, rng: random.Random) -> str:
    values = {k: v for k, v in ctx.items() if v is not None}
    values.setdefault("comma_name", f", {ctx['name']}" if ctx.get("name") else "")
    return _tidy(_cap(expand(template, rng).format(**values)))


def compose(kind: str, ctx: dict, rng: random.Random | None = None,
            recent: list[str] | None = None) -> tuple[str, str]:
    """Return (message, question_template). The template is remembered so the
    same question isn't asked again soon, and so the app knows what it asked
    about (a task, a doubt...)."""
    rng = rng or random.Random()
    avoid = set(recent or [])
    ctx = dict(ctx)
    ctx["comma_name"] = f", {ctx['name']}" if ctx.get("name") else ""

    questions, openers, stakes = BANKS.get(ctx.get("mode") or "work", BANKS["work"])
    question = _pick(questions[kind], ctx, rng, avoid) or questions[kind][0]

    parts = []
    if ctx.get("returning"):
        parts.append(rng.choice(openers["returning"]))
    elif rng.random() < 0.55:
        pool = openers[kind] if kind in ("start", "review", "mind") else openers["any"] + openers.get(kind, []) * 2
        opener = _pick(pool, ctx, rng, set())
        if opener:
            parts.append(opener)
    parts.append(question)
    stakes_chance = {"wrapup": 0.6, "review": 0.35, "mind": 0.0}.get(kind, 0.25)
    if ctx.get("mode") == "weekend":
        stakes_chance /= 3
    if rng.random() < stakes_chance:
        stake = _pick(stakes["any"] + stakes.get(kind, []) * 2, ctx, rng, set())
        if stake:
            parts.append(stake)

    values = {k: v for k, v in ctx.items() if v is not None}
    text = " ".join(_cap(expand(p, rng).format(**values)) for p in parts)
    return _tidy(text), question


def followup(name: str, ctx: dict, rng: random.Random | None = None) -> str:
    rng = rng or random.Random()
    return render(rng.choice(FOLLOWUPS[name]), ctx, rng)


# ---------------------------------------------------------------------------
# Reading answers
# ---------------------------------------------------------------------------

_TIME_CUE = re.compile(
    r"\d|\b(am|pm|noon|midday|now|first|after|before|then|once|when|until|by|"
    r"morning|afternoon|evening|tonight|lunch|today|tomorrow|later|next|"
    r"monday|tuesday|wednesday|thursday|friday)\b", re.I)

_NOT_YET = re.compile(
    r"^\s*(no|nope|not yet|not really|nah|behind|stuck|blocked|didn'?t|haven'?t|"
    r"hasn'?t|couldn'?t|wasn'?t|nothing|barely|sort of|kind of|partly|half)\b"
    r"|\b(not yet|not done|not finished|got stuck|i'?m stuck|blocked|behind|ran out of time|didn'?t get)\b",
    re.I)


def lacks_when(answer: str) -> bool:
    """True for a plan that says what but not when ("write the report")."""
    a = answer.strip()
    return bool(a) and len(a) < 400 and not _TIME_CUE.search(a)


def sounds_not_done(answer: str) -> bool:
    return bool(_NOT_YET.search(answer))


# ---------------------------------------------------------------------------
# Positive wording
# ---------------------------------------------------------------------------

_PREFIXES = re.compile(
    r"^\s*(?:(?:i|we)\s+)?(?:(?:really|still|definitely)\s+)?"
    r"(?:don'?t forget to|do not forget to|remember to|need to|needs to|have to|has to|"
    r"must|should|ought to|gotta|got to|try to|try and|finally|get round to|get around to)\s+",
    re.I)
_NEGATIVE = re.compile(
    r"\b(don'?t|do not|stop|avoid|never|no more|quit|not|won'?t|can'?t|cannot|"
    r"mustn'?t|shouldn'?t|without|less|procrastinat\w*|put(?:ting)? off)\b", re.I)


def positive(text: str) -> tuple[str, bool]:
    """Strip obligation wording ("need to", "don't forget to", "should").

    Returns (cleaned, still_negative). still_negative means the item is about
    avoiding something ("stop checking Slack") and only you can say what you'll
    do instead, so the app asks.
    """
    t = text.strip()
    while True:
        new = _PREFIXES.sub("", t, count=1)
        if new == t:
            break
        t = new
    t = _cap(t.strip())
    return t, bool(_NEGATIVE.search(t))


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("...", "…")
    return re.sub(r" \?", "?", text)
