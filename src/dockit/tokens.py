"""Token estimation. Deliberately crude: four characters to a token."""

import math


def est_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)
