"""Prompt bank and composer.

Every prompt is built from three parts, each picked at random:

    [opener]  +  question  +  [stakes]

Templates use a tiny grammar so one line yields many phrasings:

    [a|b|c]      pick one alternative at random (may be nested)
    {field}      fill from context: name, boss, stakeholder, project,
                 plan, doing, later, task, mins_left, day, period

A template that mentions a field the context doesn't have (e.g. {plan}
before you've told your colleague a plan) is simply skipped, so the
colleague only "remembers" things you actually said.
"""

from __future__ import annotations

import random
import re
import string

# ---------------------------------------------------------------------------
# Questions, grouped by kind. Kinds map to the schedule windows in config.toml.
# ---------------------------------------------------------------------------

QUESTIONS: dict[str, list[str]] = {
    # First thing: get a commitment the rest of the day can refer back to.
    "start": [
        "What's the [one thing|main thing|big one] you want [done|landed|shipped] by end of day?",
        "What are you [picking up|tackling|starting with] this morning, and [why that first|what does done look like]?",
        "If today only went one way, what would you [want to have finished|be able to show me] by [five|close of play|the end of the day]?",
        "What's on [your plate|the list] today? Give me the [short|rough] version.",
        "How are you going to [split|carve up] today? What [gets your best hours|goes first]?",
        "What would make today a [good|solid|win of a] day from your side?",
        "Anything [blocking you|in your way|you're waiting on] before you [can get going|start]? And what's the first [real|concrete] task?",
        "I've got [{task}|a few things] [on my radar|on my list] for you — what are you [committing to|aiming at] today?",
    ],
    # Mid-session pulse: what are you actually doing right now?
    "checkin": [
        "What are you [working on|in the middle of|focused on] [right now|at the moment]?",
        "Quick [pulse|check|one] — what's [on your screen|in front of you] [right now|just now]?",
        "How's it going? What [have you got open|are you deep in]?",
        "[Where are you at|What's the status]? [Just|Only] a line is fine.",
        "What did the last [half hour|hour or so|stretch] [go on|get spent on]?",
        "Are you still on {doing}, or has something [else|new] [pulled you away|taken over]?",
        "Is what you're doing now [moving|getting you closer to] {plan}? [How|In what way]?",
        "How's {doing} [coming along|going]? [Nearly there|Stuck anywhere]?",
        "If I [walked over|looked over your shoulder] right now, what would I see you [doing|working on]?",
    ],
    # What's next / later: get them to name and schedule the next thing.
    "later": [
        "What [needs to happen|do you need to do] [later today|this afternoon|after this]?",
        "What's [next up|the next thing] once you're [done with|past] {doing}? When will you [start|get to] it?",
        "When are you going to [get to|fit in] {task}? [Today|Tomorrow|This week]?",
        "What [have you been putting off|keeps slipping] that we should [pin a time on|schedule]?",
        "What's the [one|single] thing you [need|want] to [remember|not drop] for later?",
        "How [are you planning to|will you] [use|spend] the [rest of the day|next couple of hours]?",
        "Anything [you need from someone else|you're waiting on] before you can [move on|do the next bit]? When will you [chase it|follow up]?",
    ],
    # Accountability: did the thing get finished?
    "progress": [
        "[This morning|Earlier] you said {plan}. [How's that going|Where are you with that|Is that done]?",
        "Did {task} [get finished|get done|land]? If not, [what's left|what's in the way]?",
        "What have you [actually|properly] finished since we last spoke?",
        "[Honest answer|Be straight with me] — are you on track for today, ahead, or behind? [What would you change|What needs to give]?",
        "Of what you planned, what's [done|ticked off], and what's [at risk|wobbling]?",
        "You mentioned {later} — has that [happened|started] yet? When will it?",
        "What's the [smallest|next] [step|chunk] you could finish in the next [30 minutes|half hour|hour]?",
        "How [close|far] is {doing} from [done|finished|something I can look at]?",
    ],
    # End-of-day push: urgency, close things out.
    "wrapup": [
        "About {mins_left} minutes [left|to go] today. What can you [close out|finish|get over the line] before then?",
        "[Clock's ticking|Home stretch|Last push] — what's the [one thing|last thing] you can [finish|ship] in the next {mins_left} minutes?",
        "Can {plan} [still|realistically] get done today? If not, what's the [cut-down|smallest useful] version you could [finish|send me] now?",
        "[Let's land something|Let's not leave things half done]. What [are you wrapping up|will you finish] before you [stop|log off]?",
        "Is {task} [going to make it|finishable] today, or should we [move it|push it] to tomorrow?",
        "What would you [need to finish|have to wrap up] in the next {mins_left} minutes for today to feel [done|like a win]?",
        "What's [half-done|open] that you could [tidy up|close off] [quickly|in a few minutes] before the end of the day?",
    ],
    # End of day: celebrate and record achievements.
    "review": [
        "What did you [achieve|get done|finish] today? [Brag a little|Don't undersell it].",
        "[Before you go|Wrapping up] — what [went well|got done] today, and what's [carrying over|rolling to tomorrow]?",
        "What can I [tell {stakeholder}|put in the update] about today?",
        "What's the [first thing|one thing] you'll [pick up|do] tomorrow [morning|]?",
        "How did today [compare to|stack up against] {plan}?",
        "What [moved forward|got better] today because of you?",
        "Anything [unfinished|still open] I should know about? When will it [get done|land]?",
    ],
}

# Optional first sentence. Kept short so the question stays the focus.
OPENERS: dict[str, list[str]] = {
    "any": [
        "Hey{comma_name}.", "Hi{comma_name}.", "Quick one{comma_name}.",
        "[Got a sec|Got a minute]{comma_name}?", "Checking in.", "{boss} here.",
    ],
    "start": ["Morning{comma_name}!", "[Happy|Good] {day}{comma_name}.", "Right, new day."],
    "wrapup": ["[Nearly|Almost] [time|there]{comma_name}.", "Heads up — the day's nearly done."],
    "review": ["[Nice work today|That's a wrap]{comma_name}.", "[Before you shut the laptop|Before you head off]..."],
}

# Optional last sentence: reminds you someone is relying on the work.
STAKES: dict[str, list[str]] = {
    "any": [
        "I'm [pulling together|writing] the update for {stakeholder} [later|this afternoon].",
        "{stakeholder} [asked me|was asking] how {project} is going.",
        "I want to [make sure|check] we're not [stuck|blocked] on anything.",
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
    # Prefer templates that reference what you said earlier: they make the
    # colleague feel like they're paying attention.
    weights = [3 if fields_in(t) & {"plan", "doing", "later", "task"} else 1 for t in choices]
    return rng.choices(choices, weights=weights)[0]


def compose(kind: str, ctx: dict, rng: random.Random | None = None,
            recent: list[str] | None = None) -> tuple[str, str]:
    """Return (message, question_template). The template id is stored so the
    same question isn't asked again soon."""
    rng = rng or random.Random()
    avoid = set(recent or [])
    ctx = dict(ctx)
    ctx["comma_name"] = f", {ctx['name']}" if ctx.get("name") else ""

    question = _pick(QUESTIONS[kind], ctx, rng, avoid)
    if question is None:  # should not happen: every kind has field-free templates
        question = QUESTIONS[kind][0]

    parts = []
    if rng.random() < 0.55:
        pool = OPENERS[kind] if kind in ("start", "review") else OPENERS["any"] + OPENERS.get(kind, []) * 2
        opener = _pick(pool, ctx, rng, set())
        if opener:
            parts.append(opener)
    parts.append(question)
    stakes_chance = {"wrapup": 0.6, "review": 0.35}.get(kind, 0.25)
    if rng.random() < stakes_chance:
        stake = _pick(STAKES["any"] + STAKES.get(kind, []) * 2, ctx, rng, set())
        if stake:
            parts.append(stake)

    values = {k: v for k, v in ctx.items() if v is not None}
    text = " ".join(_cap(expand(p, rng).format(**values)) for p in parts)
    return _tidy(text), question


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("...", "…")
    return re.sub(r" \?", "?", text)
