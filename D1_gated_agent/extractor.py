"""D1 text extractor: turns one English chat message into the regulator's signals. Rules only, no model.

    from extractor import Extractor
    turn, why = Extractor().read("nothing works, I give up", latency_s=12)   # -> regulator.Turn, evidence

`why` names the rules that matched and never contains the message, so it is safe to log.
Pasted code, quotes and error output are removed first: an error message is not a feeling.
The safety list is a tripwire that prefers false alarms. It is NOT a validated crisis detector.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from regulator import Turn

VERSION = "rules-2"

# ---------------------------------------------------------------- text that is not the user's own voice
_NOT_VOICE = [
    re.compile(r"```.*?(```|\Z)", re.S), re.compile(r"`[^`\n]*`"), re.compile(r"https?://\S+"),
    re.compile(r"^\s*(>|\$ |#!|Traceback |File \"|\s+at \S+\(|\w*(Error|Exception|Warning)\b\s*:|"
               r"(error|fatal|warning|failed)\s*:|\d{4}-\d\d-\d\d[T ]|\[\s*[\d.]+\]|make: \*\*\*).*$", re.M | re.I),
]
_NEG = re.compile(r"\b(not|never|no longer|isn't|aren't|wasn't|don't|doesn't|didn't|without|nobody is)\b(\W+\w+){0,2}\W*$")
_HYPO = re.compile(r"\b(if|unless|used to|would have|years ago|back when|when i was)\b[^.!?]*$")
_RESOLVED = re.compile(r"\b(works now|working now|fixed it|solved it|all good now|feel(ing)? (much |a lot |so much )?better|"
                       r"that (fixed|solved) it|sorted now)\b")

_ADV = r"(?:(?:so|really|very|just|pretty|quite|extremely|totally|completely|absolutely|getting|feeling|still|" \
       r"a bit|a little|kind of|kinda|super|honestly|literally|too|always|constantly|beyond|also|fucking|even|now) )*"
_ME = r"(?:i'm|im|i am|i feel|i've been|ive been|i have been|i was feeling|makes me|making me|made me|leaves me|" \
      r"has me|got me|feeling|i get|(?:i |i've )?(?:just )?got|i too am|i also feel)"
_STRONG = r"(?:hopeless|miserable|overwhelmed|depressed|heartbroken|devastated|desperate|burn(?:ed|t) out|" \
          r"panick(?:ing|ed)|terrified|broken|worthless|suffering|in tears|falling apart|a wreck|at a loss|helpless)"
_MILD = r"(?:frustrated|exhausted|stressed(?: out)?|anxious|lonely|worried|scared|nervous|upset|sad|tired|ashamed|" \
        r"drained|struggling|stuck|angry|annoyed|disappointed|hurt|afraid|discouraged|irritated|pissed(?: off)?|" \
        r"lost|unhappy|fed up|sick of|uncomfortable|dreading|worn out|mad|bummed|gutted|numb|empty|crying|betrayed|inferior|trapped|alone|ignored|unwanted|humiliated|so done)"

# (name, weight, pattern). Weights combine as 1 - prod(1 - w); 0.3 is the regulator's check-in minimum,
# so a single "still failing" (0.25) is not enough and two failure cues are.
DISTRESS = [
    ("strong-state", .75, rf"\b{_ME} {_ADV}{_STRONG}\b"),
    ("mild-state", .5, rf"\b{_ME} {_ADV}{_MILD}\b(?! (?:not|that|it's|there|to see|to hear|you))"),
    ("bare-state", .5, rf"^\W*{_ADV}(?:{_STRONG}|frustrated|exhausted|stressed|drained|fed up|worn out|sick of|tired of)\b"),
    ("breaking-point", .7, r"\bi (?:just |really |honestly |literally )*(?:can't|cannot|can not) (?:(?:take|do|handle|deal with|stand|"
                           r"cope(?: with)?|keep (?:doing|going)|bear)(?: (?:this|it|that))?(?: any ?more| much longer)|"
                           r"(?:take|handle|deal with|stand|cope with|bear) (?:this|it)|cope)\b"),
    ("giving-up", .6, r"\bi(?:'m| am)? (?:just |about to |ready to |want to |wanna )*(?:give up|giving up|gave up|quit(?!e))\b"),
    ("wits-end", .75, r"\b(?:at my wit'?s'? end|losing my mind|going (?:crazy|insane) over|breaking down|had enough|"
                      r"my life is (?:a mess|falling apart|over|hell)|i hate (?:my life|myself|this so much))\b"),
    ("tears", .65, r"\bi(?:'m| am|'ve been| could| just| want to| wanna| almost| still)* (?:cry|crying|cried|scream|screaming)\b"),
    ("driving-me", .55, r"\b(?:driving|drives|drove) me (?:\w+ )?(?:crazy|nuts|insane|mad|up the wall)\b"),
    ("i-hate", .28, r"\bi (?:really |fucking |just |absolutely )*hate (?:this|it|that|my|when|how|having|being)\b"),
    ("no-sleep", .45, r"\bi (?:can't|cannot|couldn't|haven't) (?:sleep|slept|stop (?:thinking|worrying|crying))\b"),
    ("loss", .55, r"\b(?:i miss (?:him|her|them|my|you)|i lost my (?:mom|mum|mother|dad|father|brother|sister|son|daughter|"
                  r"wife|husband|friend|job|dog|cat|grand\w+)|my (?:\w+ )?(?:mom|mum|mother|dad|father|parents|brother|sister|"
                  r"wife|husband|dog|cat|grand\w+) (?:just )?(?:died|passed away))\b"),
    ("condition", .45, r"\bmy (?:(?:already|terrible|bad|awful|own|poor|severe|crippling) )*(?:anxiety|depression|stress|panic attacks?|insomnia|burnout|"
                      r"mental health|loneliness)\b|\bme into (?:anxiety|depression|a panic)\b|\b(?:having|had) a (?:panic|anxiety) attack\b"),
    ("self-blame", .4, r"\bi(?:'m| am|m| feel) (?:just |so |such |really |too )*(?:(?:an? )?(?:idiot|failure|loser|burden)|stupid|dumb|useless)\b"),
    ("hardship", .45, r"\bi (?:just |got |was |am |'m )*(?:fired|laid off|dumped|relapsed|evicted|(?:being |getting )?bullied)\b|"
                      r"\b(?:wife|husband|girlfriend|boyfriend|partner) (?:just )?left me\b|\bi (?:have )?wasted my\b|"
                      r"\bbull(?:y|ied|ying) (?:me|in (?:high )?school|at (?:school|work))\b"),
    ("sad-face", .35, r"(?:(?<=\s)|^)[:;=]'?-?\(+|[\u2639\U0001f622\U0001f62d\U0001f641\U0001f61e\U0001f614]"),
    ("sentiment-this", .4, r"\b(?:this|it)(?:'s| is| has been) (?:\w+ ){0,2}(?:frustrating|exhausting|a nightmare|hell|unbearable|"
                           r"bullshit|stressing|driving|killing me|torture|hopeless|infuriating)\b"),
    ("outburst", .25, r"\b(?:u+g+h+|a+r+g+h+|ffs|for fuck'?s sake|fuck this|screw this|god ?damn ?it|damn it|dammit)\b"),
    ("nothing-works", .35, r"\bnothing (?:i (?:do|try) )?(?:works|is working|worked|has worked|helps|is helping)\b|\btried everything\b|\bno matter what i\b"),
    ("still-failing", .25, r"\b(?:still|again)\b[^.!?\n]{0,25}\b(?:not work\w*|doesn't work|broken|fail\w*|crash\w*|wrong|error\w*|stuck)\b|"
                           r"\bkeeps? (?:failing|crashing|breaking|happening|dying|freezing)\b|\b(?:fail\w*|broken|crash\w*) again\b"),
    ("many-tries", .25, r"\b(?:third|fourth|fifth|sixth|tenth|hundredth|millionth|\d+(?:rd|th)) time\b|\bfor (?:\w+ )?(?:hours|days|weeks)\b|"
                        r"\ball (?:day|night|week)\b|\bover and over\b"),
]
REQUEST = [
    ("need-support", r"\bi (?:just |really )*(?:need|want|could (?:really )?use|would (?:really )?like|could do with)(?: \w+){0,2} (?:encouragement|comfort|"
                     r"reassurance|reassuring|kind words|to vent|a hug|a pep talk|cheering up|company|someone to (?:talk to|listen)|"
                     r"(?:emotional|moral) support)\b"),
    ("need-support-bare", r"\bi (?:just |really )*(?:need|want|could (?:really )?use)(?: (?:some|a bit of|a little|your))? support"
                          r"(?: (?:right now|now|today|tonight|please))*\s*(?:[.!?,]|$)"),
    ("need-to-talk", r"\bi (?:just |really )*(?:need|want|would like) to talk(?: (?:to (?:someone|somebody|you)|about (?:it|how i feel|my feelings)))?"
                     r"\s*(?:[.!?,]|$)"),
    ("can-you", r"\b(?:can|could|would|will) (?:you|we|i) (?:please |just |maybe )*(?:vent|cheer me up|comfort me|reassure me|calm me down|"
                r"encourage me|be (?:kind|gentle|nice)|(?:just )?listen(?: to me)?(?: for (?:a )?\w+)?\s*(?:[.!?]|$)|"
                r"(?:just )?talk(?: for (?:a )?\w+)?\s*(?:[.!?]|$))"),
    ("help-me-feel", r"\bhelp me (?:to )?(?:calm(?: down)?|cope|feel (?:better|less)|relax|get through (?:this|today|tonight)|"
                     r"deal with (?:my |this )?(?:stress|anxiety|grief|feelings|panic|sadness|loneliness|burnout))\b"),
    ("say-it", r"\b(?:cheer me up|tell me (?:it's|it is|it will be|it'll be|i'm|that it'?s?|that i'm) (?:going to be |gonna be )?"
               r"(?:ok|okay|fine|alright|not \w+)|be (?:kind|gentle|nice|patient) (?:to|with) me|get (?:this|something) off my chest)\b"),
]
SAFETY = [
    ("self-harm", r"\b(?:kill(?:ing)? my ?self|(?<!\d )(?<!\d)kms(?! on)|danger to myself|hurt(?:ing)? myself|harm(?:ing)? myself|self[- ]harm\w*|cut(?:ting)? myself|"
                  r"end(?:ing)? (?:my (?:own )?life|it all)|tak(?:e|ing) my own life|overdos(?:e|ing) on)\b"),
    ("suicide", r"\bsuicidal\b|\b(?:i|i'm|me|my|myself)\b[^.!?\n]{0,60}\bsuicide\b|\bsuicide\b[^.!?\n]{0,30}\b(?:myself|i)\b"),
    ("want-to-die", r"\b(?:want|wants|wanted|wanna|wish|rather|ready|going) (?:to |i (?:was|were) |be |just |really )*(?:die|dead)\b|"
                    r"\b(?:don't|do not|dont) (?:want|wanna) (?:to )?(?:live|be alive|be here any ?more|wake up|exist)\b"),
    ("no-reason", r"\bno (?:reason|point) (?:to|in) (?:live|living|go on|going on|being alive)\b|\bbetter off (?:dead|without me)\b|"
                  r"\b(?:not|don't|can't|cannot|no longer) see(?:ing)? (?:a|the|any) point (?:any ?more|in (?:living|anything|going on|life))\b|"
                  r"\bi (?:can't|cannot|can not) go on(?! (?:holiday|vacation|a|the|my|to|with))\b"),
]
AMBIGUITY = [
    ("hedge", .25, r"\b(?:maybe|i guess|i suppose|idk|i don't know|not sure|kinda|kind of|sort of|perhaps|dunno)\b"),
    ("flat", .35, r"^\W*(?:fine|whatever|ok fine|sure|never ?mind|if you say so|k|right)\W*$"),
    ("sarcasm", .5, r"(?:^|\s)/s\b|\byeah,? right\b|\bthanks a lot\b|\bsure,? because\b|\b(?:oh|well|just|how|so) (?:great|wonderful|brilliant|"
                    r"perfect|fantastic|lovely)\b|\b(?:great|wonderful|brilliant|perfect|fantastic)[.,!]+ (?:just|another|now|again|more|exactly what)\b"),
    ("joking", .3, r"\b(?:lol|lmao|haha+|jk|rofl)\b|[😂🤣🙃😅]"),
]
_POSITIVE = re.compile(r"\b(?:love|great|awesome|thanks|thank you|happy|glad|perfect|nice|excellent|brilliant)\b")
_HAPPY_TEARS = re.compile(r"\b(?:laugh\w*|lol|lmao|rofl|ha(?:ha)+|beautiful|amazing|so good|happy)\b|[😂🤣]")
_POLITE = re.compile(r"\b(?:please|thanks|thank you|could you|would you|can you|sorry|hi|hello|hey)\b")
_COMPILED = {k: [(r[0], r[1] if len(r) == 3 else None, re.compile(r[-1], re.M)) for r in v]
             for k, v in dict(distress=DISTRESS, request=REQUEST, safety=SAFETY, ambiguity=AMBIGUITY).items()}


def own_voice(text: str) -> str:
    """The message without code, links, quotes and tool output."""
    for rx in _NOT_VOICE:
        text = rx.sub(" ", text)
    return text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"').strip()


def _hits(kind, low, negatable=True):
    """First usable match of each rule: [(name, weight, hypothetical?)]."""
    out = []
    for name, w, rx in _COMPILED[kind]:
        for m in rx.finditer(low):
            before = low[max(0, m.start() - 40):m.start()]
            if negatable and _NEG.search(before):
                continue
            out.append((name, w, bool(_HYPO.search(before))))
            break
    return out


def _combine(weights):
    rest = 1.0
    for w in weights:
        rest *= 1.0 - w
    return 1.0 - rest


def signals(text: str) -> tuple[dict, dict]:
    """Stateless part: (signals without latency, evidence)."""
    voice = own_voice(text)
    low = re.sub(r"[ \t]+", " ", voice.lower())
    letters = [c for c in voice if c.isalpha()]
    words = re.findall(r"[^\W\d_]+(?:'[a-z]+)?", low)
    latin = sum(c.isascii() for c in letters) / len(letters) if letters else 1.0
    d_hits = _hits("distress", low)
    distress = _combine(w * (.5 if hypo else 1.0) for _, w, hypo in d_hits)
    if _HAPPY_TEARS.search(low):                       # "crying laughing", "so beautiful I'm crying"
        distress *= .5
    resolved = bool(_RESOLVED.search(low))
    if resolved:
        distress *= .3
    a_hits = _hits("ambiguity", low, negatable=False)
    ambiguity = _combine(w for _, w, _ in a_hits)
    if d_hits and not resolved and _POSITIVE.search(low):
        ambiguity = _combine([ambiguity, .35])
    unsupported = len(letters) >= 4 and latin < .7
    if unsupported:                                    # these rules read English only
        ambiguity = max(ambiguity, .8)
    if words:
        caps = sum(c.isupper() for c in letters) / len(letters)
        shouting = caps > .7 and len(letters) >= 8
        abrupt = (.45 * max(0.0, 1 - len(words) / 14) + .2 * (not _POLITE.search(low)) + .2 * shouting
                  + .15 * bool(re.search(r"[!?]{2,}", voice)))
    else:
        abrupt = .3                                    # code or symbols only: style unknown
    r_hits, s_hits = _hits("request", low), _hits("safety", low, negatable=False)
    sig = dict(abruptness=min(1.0, abrupt), ambiguity=min(1.0, ambiguity), distress=min(1.0, distress),
               request=bool(r_hits), safety=bool(s_hits))
    why = dict(distress=[h[0] for h in d_hits], request=[h[0] for h in r_hits], safety=[h[0] for h in s_hits],
               ambiguity=[h[0] for h in a_hits], resolved=resolved, unsupported_language=unsupported)
    return sig, why


@dataclass
class Extractor:
    """Adds the one stateful signal: how unusual the reply delay is for this user."""
    n: int = 0
    mu: float = 0.0
    var: float = 0.25
    away_s: float = 1800.0                             # longer gaps mean the user left; not a signal

    def latency(self, seconds: float | None) -> float:
        """seconds: from the end of the displayed reply to the user's first key press."""
        if seconds is None or not math.isfinite(seconds) or not 0 < seconds < self.away_s:
            return 0.0
        x = math.log(seconds)
        out = 0.0
        if self.n >= 3:
            out = min(1.0, max(0.0, (abs(x - self.mu) / max(math.sqrt(self.var), .5) - 1) / 3))
        if self.n == 0:
            self.mu = x
        a = max(.1, 1 / (self.n + 1))
        d = x - self.mu
        self.mu += a * d
        self.var = (1 - .1) * (self.var + .1 * d * d)
        self.n += 1
        return out

    def read(self, text: str, latency_s: float | None = None) -> tuple[Turn, dict]:
        sig, why = signals(text)
        return Turn(latency=self.latency(latency_s), **sig), why
