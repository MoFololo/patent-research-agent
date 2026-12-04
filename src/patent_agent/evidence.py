"""Sentence/paragraph-aware exact source windows and feature-balanced BM25 selection."""
import re


def source_windows(text, maximum=1000):
    """Return original offsets. Split oversized sentences at whitespace if possible."""
    units = []
    for match in re.finditer(r'\S.*?(?:[.!?](?=\s|$)|\n[ \t]*\n|$)', text, re.S):
        a, b = match.span()
        while b > a and text[b - 1].isspace():
            b -= 1
        while b - a > maximum:
            end = text.rfind(' ', a, a + maximum + 1)
            if end <= a:
                end = a + maximum
            units.append((a, end))
            a = end
            while a < b and text[a].isspace():
                a += 1
        if b > a:
            units.append((a, b))
    windows = []
    for a, b in units:
        if windows and b - windows[-1][0] <= maximum and not re.search(r'\n\s*\n', text[windows[-1][1]:a]):
            windows[-1] = (windows[-1][0], b)
        else:
            windows.append((a, b))
    return windows


# Local online feature queries only. Frozen baseline tokenization is unchanged.
STOP_WORDS = set('a an the and or of for to from in on at by with without into through as is are be been being that this these those it its their they such which who when where while if then than also based uses use used using includes include including may can will'.split())


def feature_tokens(value):
    from patent_agent.bm25 import tokenize
    return set(tokenize(value)) - STOP_WORDS
