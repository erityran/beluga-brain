"""Send the main rules separately. Sharing the opening budget cut off rules."""

from beluga import root
from beluga.hooks import location
from beluga.hooks.context import document


def rules(data):
    if location(data) == root():
        return document("Rules.md")
