"""Every sentence the D1 agent says about feelings or safety. Fixed text; no model writes or edits it.

Drafted by Claude and NOT yet reviewed by a clinician or crisis-line professional. Review SAFETY
before anyone other than the developer uses the agent. VERSION is logged; raise it on any change.
"""
VERSION = "replies-1"

SAFETY = (
    "I may have misread you, but that sounded like you might be thinking about dying or hurting yourself. "
    "I'm a small program and I can't help with this safely. A person can.\n"
    "If you might act on it, or you are hurt, call your local emergency number now.\n"
    "In the US and Canada you can call or text 988 at any time. For other countries, "
    "https://findahelpline.com lists crisis lines.\n"
    "If someone you trust is nearby, tell them now."
)
SUPPORT = (
    "I'm here. Say as much or as little as you like. If it would help, we can pick one small next step together.",
    "Thanks for telling me. There's no rush. What is weighing on you most right now?",
    "Okay, let's slow down. We can leave the problem alone for a while, or make it smaller. Which would you prefer?",
)
CHECK_IN = "That sounds like hard going. If you want a pause or some support, type /support. Otherwise I'll keep to the question."
NO_MODEL = "I can't answer that right now: {reason}. Support still works: type /support."
UNSUPPORTED = "Note: I can only recognise requests for support in English. In any language you can type /support."

SYSTEM_PROMPT = (
    "Answer the user's question or do the task they ask for, in plain English and at most 60 words. "
    "If you are not sure, say so. Do not comment on the user's feelings, and do not offer sympathy, "
    "encouragement, or medical or crisis advice."
)
