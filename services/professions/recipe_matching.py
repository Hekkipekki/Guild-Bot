from dataclasses import dataclass
from difflib import SequenceMatcher
import re
import unicodedata


_WORD_ALIASES = {"pot": "potion", "neck": "necklace", "bracers": "bracer"}
_FILLER_WORDS = {"a", "an", "and", "enchant", "of", "the"}
_LIST_PREFIX = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)")


@dataclass(frozen=True)
class RecipeMatch:
    typed: str
    candidates: tuple[str, ...]
    suggested: str | None = None


def _words(text: str) -> tuple[str, ...]:
    text = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.replace("’", "").replace("'", "").replace("offhand", "off hand")
    words = re.findall(r"[^\W_]+", text)
    return tuple(_WORD_ALIASES.get(word, word) for word in words if word not in _FILLER_WORDS)


def split_recipe_list(text: str, recipes: dict[str, str]) -> list[str]:
    """Keep punctuation in exact names while accepting a pasted list."""
    catalog_names = {_words(name) for name in recipes}
    seen = set()
    result = []
    for line in text.splitlines():
        line = _LIST_PREFIX.sub("", line).strip()
        parts = [line] if _words(line) in catalog_names else re.split(r"[,;]", line)
        for part in parts:
            part = _LIST_PREFIX.sub("", part).strip()
            normalized = _words(part)
            if normalized and normalized not in seen:
                seen.add(normalized)
                result.append(part)
    return result


def _similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def _score(query: tuple[str, ...], name: tuple[str, ...]) -> float:
    typed = " ".join(query)
    canonical = " ".join(name)
    if query == name:
        return 1.0
    if len(query) == 1 and len(typed) >= 3 and typed == "".join(word[0] for word in name):
        return 0.96
    if len(typed) < 3:
        return 0.0
    if set(query) <= set(name):
        return 0.88 + 0.10 * len(query) / len(name)
    compact = "".join(query)
    if len(compact) >= 6 and any(
        compact == "".join(name[start:stop])
        for start in range(len(name))
        for stop in range(start + 1, len(name) + 1)
    ):
        return 0.90
    score = max(_similarity(typed, canonical), _similarity(" ".join(sorted(query)), " ".join(sorted(name))))
    if len(query) > 1:
        # A misspelled phrase can still match a longer recipe whose other words are omitted.
        close_words = [max(_similarity(word, candidate) for candidate in name) for word in query]
        if min(close_words) >= 0.65:
            score = max(score, 0.88 * sum(close_words) / max(len(query), min(len(name), len(query) + 1)))
    return score


def match_recipes(typed_names: list[str], recipes: dict[str, str]) -> list[RecipeMatch]:
    catalog = [(name, _words(name)) for name in recipes]
    result = []
    for typed in typed_names:
        query = _words(typed)
        if not query:
            result.append(RecipeMatch(typed, ()))
            continue
        ranked = sorted(
            ((_score(query, words), name) for name, words in catalog if words),
            key=lambda match: (-match[0], match[1].casefold()),
        )
        close = [(score, name) for score, name in ranked[:5] if score >= 0.69]
        if not close:
            result.append(RecipeMatch(typed, ()))
            continue
        top_score, top_name = close[0]
        runner_up = close[1][0] if len(close) > 1 else 0.0
        exact = top_score == 1.0 and runner_up < 1.0
        confident = top_score >= 0.82 and top_score - runner_up >= 0.06
        result.append(RecipeMatch(typed, tuple(name for _, name in close), top_name if exact or confident else None))
    return result
