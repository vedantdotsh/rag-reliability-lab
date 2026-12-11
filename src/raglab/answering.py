from __future__ import annotations

import re

from raglab.models import RetrievedDocument
from raglab.retriever import tokenize

ABSTENTION_ANSWER = "I could not find supporting context."
_NUMBER = re.compile(r"\b\d+(?::\d+)?\b")
_TIME_UNIT = r"(?:minutes?|hours?|days?|weeks?|months?|years?|business day)"
_WH_AHEAD = (
    r"(?=(?:(?:in|for|on|at|by|to|from|with|of)\s+)?"
    r"(?:how|what|which|who|whom|whose|where|when|why)\b)"
)
_PART_BOUNDARY = re.compile(
    rf"(?:,\s*(?:and\s+|or\s+)?|\s+(?:and|or)\s+){_WH_AHEAD}", re.IGNORECASE
)
# Only an explicit "and/or <wh-word>" makes a question multi-part; a bare ", when" or
# ", who" usually starts a subordinate or relative clause of a single question.
_COORDINATED_PART = re.compile(rf"(?:,\s*|\s+)(?:and|or)\s+{_WH_AHEAD}", re.IGNORECASE)
_AUXILIARY = r"(?:is|are|was|were|do|does|did|can|could|will|would|should|may|must|has|have)"
# A part must open as its own question; a leading "When X happens," is a condition.
_QUESTION_START = re.compile(
    r"(?:(?:in|for|on|at|by|to|from|with|of)\s+)?(?:how|what|which|who|whom|whose|where|why)\b"
    rf"|when\s+{_AUXILIARY}\b",
    re.IGNORECASE,
)
# A clause that points back ("who can enable it?", "which ones…") is not self-contained.
_BACK_REFERENCE = re.compile(
    r"\b(?:it|its|they|them|their|this|that|these|those|one|ones|such|former|latter)\b",
    re.IGNORECASE,
)
# After this opening, a part must keep a clause body of at least two words, including a
# content word ("how long | are daily backups retained"). This is a word count, not a
# grammar check; it rejects elliptical follow-ups ("and why?", "and how long?", "and for
# whom?", "which settings?") that leave at most one word.
_QUESTION_OPENING = re.compile(
    r"(?:(?:in|for|on|at|by|to|from|with|of)\s+)?(?:what|which|who|whom|whose|where|why|when"
    r"|how(?:\s+(?:long|often|many|much|quickly|frequent|frequently|soon|far))?)\b",
    re.IGNORECASE,
)


def _sentences(text: str) -> list[str]:
    # ponytail: split at sentence punctuation plus whitespace; abbreviations need a real segmenter.
    return [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+", text)
        if part.strip()
    ]


def _verification_question(question: str) -> bool:
    lowered = question.strip().lower()
    return bool(
        re.match(r"(?:are|can|could|do|does|is|was|were|will)\b", lowered)
        or re.search(r"\b(?:is|was) (?:that|this|the claim) (?:accurate|allowed|correct|true)\b", lowered)
        or re.search(r"\b(?:is|does|can|are) (?:this|that|it)\b", lowered)
        or "outcome" in lowered
    )


def _conflicting_facts(question: str, candidates: list[tuple[float, int, str, str]]) -> bool:
    question_terms = set(tokenize(question))
    facts = []
    for _, _, sentence, document_id in candidates:
        numbers = tuple(_NUMBER.findall(sentence.lower()))
        if numbers:
            core = tuple(tokenize(_NUMBER.sub("", sentence)))
            facts.append((core, numbers, document_id))
    for index, (left, left_numbers, left_document) in enumerate(facts):
        for right, right_numbers, right_document in facts[index + 1:]:
            if (
                left_document != right_document
                and left == right
                and len(set(left) & question_terms) >= 2
                and left_numbers != right_numbers
            ):
                return True
    return False


def _has_phone_value(sentence: str) -> bool:
    explicit = re.search(r"\+\d[\d ().-]{6,}\d", sentence)
    if explicit:
        return True
    match = re.search(
        r"\b(?:phone|telephone|tel|call|contact)(?: number)?\b\D{0,20}"
        r"(\d[\d ().-]{6,}\d)",
        sentence,
        re.IGNORECASE,
    )
    if not match or re.fullmatch(r"\d{4}-\d{2}-\d{2}", match.group(1)):
        return False
    return len(re.sub(r"\D", "", match.group(1))) >= 7


def _supports_requested_detail(
    question: str, candidates: list[tuple[float, int, str, str]]
) -> bool:
    """Reject related passages that do not contain the kind of fact being requested."""
    lowered = question.lower()
    sentences = [sentence for _, _, sentence, _ in candidates]
    evidence = " ".join(sentences).lower()
    verification = _verification_question(question)

    if not verification:
        requested_numbers = set(_NUMBER.findall(lowered))
        if requested_numbers - set(_NUMBER.findall(evidence)):
            return False
        typed_numbers = re.findall(r"\b([a-z][a-z-]+)\s+(\d+)\b", lowered)
        if any(
            not re.search(rf"\b{re.escape(kind)}\s+{re.escape(number)}\b", evidence)
            for kind, number in typed_numbers
        ):
            return False
    if "phone number" in lowered and not any(_has_phone_value(sentence) for sentence in sentences):
        return False
    if (
        "url" in lowered
        and any(word in lowered for word in ("base", "exact", "format"))
        and not any(re.search(r"https?://\S+", sentence, re.IGNORECASE) for sentence in sentences)
    ):
        return False
    if "status code" in lowered and not re.search(r"\bhttp\s+\d{3}\b", evidence):
        return False
    if "format" in lowered and not re.search(
        r"\b(?:format|syntax|pattern|example)\b|\b(?:delivered|provided|returned) as\b",
        evidence,
    ):
        return False
    if any(phrase in lowered for phrase in ("how long", "retention duration")) and not re.search(
        rf"\b\d+(?:[- ]{_TIME_UNIT}|\s*:\s*\d+)|monday through friday", evidence
    ):
        return False
    if re.search(r"\b(?:how many|maximum number)\b", lowered) and not _NUMBER.search(evidence):
        return False
    if "simultaneously" in lowered and not re.search(
        r"\b(?:simultaneously|concurrent(?:ly)?|at (?:a time|once))\b", evidence
    ):
        return False
    if "besides" in lowered and not re.search(
        r"\b(?:besides|other|include|including|such as|for example)\b", evidence
    ):
        return False
    if "physical region" in lowered:
        named_region = any(
            re.search(
                r"\b(?:stored|hosted|located|kept)\s+(?:in|at|within)\s+"
                r"(?!a\b|an\b|the\b|another\b|separate\b)[A-Z][\w-]+",
                sentence,
            )
            or re.search(r"\bregion\s+(?:is|:)\s+[A-Z][\w-]+", sentence)
            for sentence in sentences
        )
        if not named_region and not re.search(r"\b[a-z]{2}-[a-z]+-\d\b", evidence):
            return False
    if "exact" in lowered and "header" in lowered and " that " in lowered:
        relation = set(tokenize(lowered.split(" that ", 1)[1]))
        if relation and max(
            (len(relation & set(tokenize(sentence))) / len(relation) for sentence in sentences),
            default=0,
        ) < 0.75:
            return False
    return not (
        re.search(r"\bwhich\s+(?:\w+[ -])?algorithm\b", lowered)
        and "algorithm" not in evidence
    )


def _related(left: str, right: str) -> bool:
    """Match plurals and verb/-ment nouns the light stemmer misses (log/logs, acknowledge/
    acknowledgment). Deliberately narrower than prefix matching, which conflates words such
    as product/production or depart/department."""
    if left == right:
        return True
    shorter, longer = sorted((left, right), key=len)
    if longer in {f"{shorter}s", f"{shorter}es"}:
        return True
    return shorter.endswith("e") and longer.removesuffix("s") in {
        f"{shorter}ment", f"{shorter[:-1]}ment"
    }


def _covered(terms: set[str], sentence_terms: set[str]) -> set[str]:
    return {term for term in terms if any(_related(term, other) for other in sentence_terms)}


def _has_clause_body(text: str) -> bool:
    """At least two words, including a content word, after the question opening."""
    opening = _QUESTION_OPENING.match(text)
    rest = text[opening.end():] if opening else text
    return len(re.findall(r"[\w/-]+", rest)) >= 2 and bool(tokenize(rest))


def _question_parts(question: str) -> list[tuple[str, set[str]]]:
    """Split clearly independent, coordinated wh-clauses and keep each clause's own terms.

    Recognition is deliberately narrow: an explicit "and/or <wh-word>" must join the parts,
    every part must open as a question followed by at least two words including a content
    word, and no part may refer back with a pronoun. Anything else returns no parts, so the
    question keeps the original single-part selection.
    """
    if not _COORDINATED_PART.search(question):
        return []
    texts = [part.strip() for part in _PART_BOUNDARY.split(question) if part.strip()]
    if len(texts) < 2 or any(
        not _QUESTION_START.match(text)
        or _BACK_REFERENCE.search(text)
        or not _has_clause_body(text)
        for text in texts
    ):
        return []
    terms = [set(tokenize(text)) for text in texts]
    parts = []
    for index, text in enumerate(texts):
        others = set().union(*(terms[:index] + terms[index + 1:]))
        if terms[index] - others:
            parts.append((text, terms[index] - others))
    return parts if len(parts) > 1 else []


def _select_evidence(
    question: str, candidates: list[tuple[float, int, str, str]], limit: int
) -> list[tuple[float, int, str, str]] | None:
    """Reserve a supporting sentence per question part while slots remain, then fill by rank.

    Every part is checked on its own, including parts past the cap, so a detail found for
    one part (such as a duration) cannot stand in for another part asking for the same kind
    of detail. Returns None when some part has no related candidate that supports it,
    including a part no candidate mentions at all. Questions without recognized parts keep
    the top-ranked selection. The caller's whole-question check may still replace the
    lowest-ranked selected sentence, including a reserved one.
    """
    terms = [set(tokenize(sentence)) for _, _, sentence, _ in candidates]
    chosen: list[int] = []
    for text, focus in _question_parts(question):
        related = [
            (len(_covered(focus, terms[index])), -index)
            for index in range(len(candidates))
            if _covered(focus, terms[index])
        ]
        options = [
            option for option in related
            if _supports_requested_detail(text, [candidates[-option[1]]])
        ]
        if not options:
            return None
        # Every part is validated, but only the first parts that fit are reserved.
        if len(chosen) < limit and -max(options)[1] not in chosen:
            chosen.append(-max(options)[1])
    for index in range(len(candidates)):
        if len(chosen) >= limit:
            break
        if index not in chosen:
            chosen.append(index)
    return [candidates[index] for index in sorted(chosen)]


def generate_extractive_answer(
    question: str,
    contexts: list[RetrievedDocument],
    *,
    max_sentences: int = 2,
) -> str:
    """Create a cited answer from source sentences that overlap the question."""
    question_terms = set(tokenize(question))
    candidates: list[tuple[float, int, str, str]] = []
    for rank, context in enumerate(contexts):
        if context.score <= 0:
            continue
        for sentence in _sentences(context.document.text):
            sentence_terms = set(tokenize(sentence))
            overlap = len(question_terms & sentence_terms)
            if not overlap:
                continue
            density = overlap / max(1, len(sentence_terms))
            score = overlap + density + context.score * 0.02 - rank * 0.05
            candidates.append((score, -rank, sentence, context.document.id))
    candidates.sort(key=lambda value: (-value[0], -value[1], value[2]))
    if not candidates or _conflicting_facts(question, candidates):
        return ABSTENTION_ANSWER
    selected = _select_evidence(question, candidates, max_sentences)
    if selected is None:
        return ABSTENTION_ANSWER
    if not _supports_requested_detail(question, selected):
        for candidate in candidates:
            if candidate in selected:
                continue
            replacement = [*selected[:-1], candidate]
            if _supports_requested_detail(question, replacement):
                selected = replacement
                break
        else:
            return ABSTENTION_ANSWER
    return " ".join(f"{sentence} [{document_id}]" for _, _, sentence, document_id in selected)
