"""Send the main rules separately. Sharing the opening budget cut off rules."""

from brainery import root
from brainery.hooks import location
from brainery.hooks.context import document


def rules(data):
    if location(data) == root():
        return document("Rules.md")
