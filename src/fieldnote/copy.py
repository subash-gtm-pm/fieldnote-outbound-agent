"""Sender-facing strings shared by the drafter and the evals.

Keeping these in one module stops the checker from drifting away from the copy
it is supposed to police.
"""

DISCLAIMER = (
    "Personalization claims are limited to verbatim excerpts in the evidence "
    "attached to this response. If public evidence is thin, the draft is a flagged "
    "general note and does not invent a personal fact. Records marked synthetic are "
    "fictional fixtures, not real people, and must not be sent."
)

FIXTURE_NOTICE = "Fixture notice: fictional prospect, do not send."

THIN_PHRASE = "enough public sources to personalize"

UNSUBSCRIBE_LINE = 'If you\'d rather I not write again, reply "unsubscribe" and I will remove you from this sequence.'

SENDER_BRIDGE = (
    "Harborline stores the traces a collector has already decided to keep and pins "
    "each one to the deploy that shipped before the page, so a review does not start "
    "from an empty query."
)

SENDER_GENERIC = (
    "Harborline helps operations and engineering leaders keep the incident evidence their existing tools already marked as worth storing."
)

ASK = (
    "If this is still an open question on your side, I can walk you through a fifteen "
    "minute version next week. If it is not a priority, you can ignore this note."
)

SPAM_PHRASES = (
    "act now",
    "limited time",
    "click here",
    "risk-free",
    "buy now",
    "100% free",
    "congratulations",
    "you have been selected",
    "double your",
    "winner",
    "guarantee",
    "urgent",
    "million dollars",
)
