"""Score offline Slovak transcripts against their references."""

import re
import unicodedata


def _words(text):
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def _edits(reference, hypothesis):
    previous = [(0, 0, index) for index in range(len(hypothesis) + 1)]
    for row, expected in enumerate(reference, 1):
        current = [(0, row, 0)]
        for column, actual in enumerate(hypothesis, 1):
            subs, deleted, inserted = previous[column - 1]
            if expected == actual:
                current.append((subs, deleted, inserted))
            else:
                ds, dd, di = previous[column]
                ins, ind, ini = current[-1]
                current.append(min(((subs + 1, deleted, inserted), (ds, dd + 1, di), (ins, ind, ini + 1)), key=sum))
        previous = current
    return previous[-1]


def word_error_counts(references, hypotheses):
    """Return corpus word error rate, ignoring punctuation and case."""
    words = substitutions = deletions = insertions = 0
    for reference, hypothesis in zip(references, hypotheses, strict=True):
        expected = _words(reference)
        s, d, i = _edits(expected, _words(hypothesis))
        words += len(expected)
        substitutions += s
        deletions += d
        insertions += i
    if not words:
        raise ValueError("corpus has no reference words")
    return {"words": words, "substitutions": substitutions, "deletions": deletions,
            "insertions": insertions, "wer": (substitutions + deletions + insertions) / words}
