"""Deterministic routing for recognizable requests."""

import re
from dataclasses import dataclass
from enum import StrEnum


class Intent(StrEnum):
    CONVERSATIONAL = "conversational"
    EXECUTION = "execution_explanation"
    INVENTORY = "workspace_inventory"
    TRANSFORM = "transform_response"
    FACTUAL = "factual"
    DOCUMENT = "document_analysis"
    CORPUS = "corpus_analysis"
    COMPARISON = "comparison"
    CONTRADICTION = "contradiction"
    RELATIONSHIPS = "relationships"
    QUALITY = "document_quality"
    ANALYTICS = "analytics"
    MIXED = "mixed"
    EXTERNAL = "external_information"


@dataclass(frozen=True)
class IntentDecision:
    kind: Intent
    confidence: float
    follow_up: bool = False
    individual: bool = False
    corpus_scope: bool = False


@dataclass(frozen=True)
class ResponseFormat:
    lines: int | None = None
    stars: bool = False

    def instruction(self) -> str:
        requirements = []
        if self.lines:
            requirements.append(
                f"Output exactly {self.lines} nonblank lines. Put one assessment "
                "per line when requested. Omit headings and blank lines."
            )
        if self.stars:
            requirements.append("Render ratings on a five-star scale using ★ and ☆.")
        return " ".join(requirements)


def response_format(message: str) -> ResponseFormat:
    words = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
    lines = re.search(
        r"\b(?:in|only|exactly|use|limit(?: it)? to)\s+"
        r"(?:(?:only|exactly)\s+)?([1-9]|one|two|three|four|five)"
        r"\s+(?:concise\s+)?lines?\b",
        message.casefold(),
    )
    count = (words.get(lines[1]) or int(lines[1])) if lines else None
    return ResponseFormat(
        lines=count,
        stars=bool(
            re.search(
                r"\bstars?\b.{0,20}\brat|\brat\w*\b.{0,25}\bstars?\b", message, re.I
            )
        ),
    )


def materially_ambiguous(message: str, decision: IntentDecision) -> bool:
    """Use a classifier only for multipart or indirect document instructions."""
    return decision.kind == Intent.FACTUAL and bool(
        re.search(
            r"\b(?:help me|put together|make sense of|"
            r"build a picture|walk me through)\b"
            r".{0,120}\b(?:documents|files|sources|reports)\b",
            message,
            re.IGNORECASE,
        )
    )


def classify(message: str, has_previous: bool = False) -> IntentDecision:
    question = " ".join(message.casefold().split())
    question = re.sub(
        r"\b(?:intresting|intersting|interresting|interesing)\b",
        "interesting",
        question,
    )

    def matches(pattern: str) -> bool:
        return re.search(pattern, question) is not None

    document = r"(?:docs?|documents?|files?|pdfs?|sources?|corpus|workspace)"
    all_documents = matches(
        rf"\b(?:all|each|every|entire|across)\b.{{0,40}}\b(?:{document}|library)\b"
        r"|\b(?:among(?:st)?|out of|across|from)\s+"
        r"(?:all of (?:them|these|those)|everything(?: uploaded)?)\b"
    )
    follow_up = has_previous and matches(
        r"\b(?:previous|earlier|remaining|those|these|that|it|instead|again|"
        r"reconsider|continue|what about|new(?:ly uploaded)? (?:files|documents)|"
        r"first|second|third|last)\b"
    )
    if matches(
        r"^(?:hi|hey|hello|thanks|thank you|good (?:morning|evening)|ok|okay)[.! ]*$"
    ):
        return IntentDecision(Intent.CONVERSATIONAL, 1.0)
    if matches(
        r"\b(?:why|how)\b[^.!?]{0,90}\b(?:did|didn't|didn’t|do|could|were)\s+(?:you|kip)\s+"
        r"(?:(?:only|just|not)\s+)?(?:ignore|skip|exclude|consider|miss|retrieve|cite|search|stop|limit|cover)\w*\b"
    ) or matches(
        r"\b(?:what evidence supports|how does kip work|what can kip do)\b"
        rf"|\b(?:which|what)\s+{document}\s+(?:were|are|did you)\s+"
        r"(?:missing|omitted|skipp?\w*|left out|exclud\w*|miss\w*)\b"
    ):
        return IntentDecision(Intent.EXECUTION, 0.97, follow_up)
    if has_previous and matches(
        r"^(?:please )?(?:(?:make|rewrite|rephrase|simplify|shorten|"
        r"expand|convert|format|"
        r"translate|turn|explain)\b.*\b(?:that|it|previous|answer|point|simpler|shorter|table)\b"
        r"|why (?:is|was) (?:that|it) (?:your|the) (?:choice|pick)"
        r"|why (?:that|it)\b|explain why[?. ]*$|change your answer"
        r"|give me an example|simpler|shorter)"
    ):
        return IntentDecision(Intent.TRANSFORM, 0.96, True)
    if matches(
        r"\b(?:browse the web|search the internet|look up online|"
        r"live stock price|today.s weather|current exchange rate)\b"
    ) and not matches(rf"\b(?:from|in|according to)\b.{{0,25}}{document}\b"):
        return IntentDecision(Intent.EXTERNAL, 0.96)
    numerical = matches(
        r"\b(?:calculate|median|average|mean|sum|variance|percentile|"
        r"correlation|standard deviation|"
        r"group by|distinct count|statistics|top \d+ by)\b"
    )
    if numerical:
        mixed = matches(
            r"\b(?:explain|compare|relate|relationship|reconcile)\b"
        ) and matches(r"\b(?:report|narrative|document|pdf|claims?)s?\b")
        return IntentDecision(
            Intent.MIXED if mixed else Intent.ANALYTICS, 0.9, follow_up
        )
    if matches(r"\b(?:contradict\w*|conflicting claims|disagree with each other)\b"):
        return IntentDecision(Intent.CONTRADICTION, 0.96, follow_up)
    if matches(
        r"\b(?:relationship|overlap|relevance|related documents|strongest claim)s?\b"
    ):
        return IntentDecision(Intent.RELATIONSHIPS, 0.88, follow_up)
    ranking = matches(
        r"\b(?:most|least)\s+(?:interesting|useful|helpful|relevant|informative|valuable)\b"
        r"|\b(?:highest|lowest)\s+quality\b|\b(?:stands? out|would you recommend)\b"
        r"|\b(?:top|bottom)\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b"
        rf"|\b(?:best|worst|strongest|weakest)\b(?=.{{0,24}}\b(?:{document}|one|overall|among)\b)"
    )
    assess = matches(r"\b(?:assess|rate|evaluate|audit|review|rank|critique)\b")
    if (ranking or assess) and (
        matches(rf"\b(?:{document}|library|which one|these|those)\b")
        or follow_up
        or all_documents
    ):
        return IntentDecision(
            Intent.QUALITY,
            0.94,
            follow_up,
            corpus_scope=all_documents or ranking or matches(r"\brank\b"),
        )
    if matches(r"\b(?:compare|comparison|differences between|contrast|versus)\b"):
        return IntentDecision(
            Intent.COMPARISON, 0.9, follow_up, corpus_scope=all_documents
        )
    if (
        matches(
            rf"^(?:please )?(?:list|show|count|how many|which|what)\b"
            rf".{{0,36}}\b{document}\b"
        )
        and (
            question.startswith(("list ", "count ", "please list ", "please count "))
            or matches(
                r"\b(?:indexed|uploaded|available|ready|status|"
                r"in (?:my|this) workspace)\b"
            )
            or matches(rf"^(?:please )?how many\s+(?:of (?:my|the) )?{document}\b")
        )
        and not matches(
            r"\b(?:mention|discuss|contradict|support|contain|"
            r"relevant|say|talk about)\b"
        )
    ):
        return IntentDecision(Intent.INVENTORY, 0.97)
    if matches(r"\b(?:summari[sz]\w*|summary|summaries|overview|synthesi[sz]\w*)\b"):
        combined = matches(r"\b(?:combined|together|overall|single|corpus|across)\b")
        intent = Intent.CORPUS if all_documents or combined else Intent.DOCUMENT
        return IntentDecision(
            intent,
            0.95,
            follow_up,
            all_documents and not combined,
            all_documents or combined,
        )
    if all_documents:
        return IntentDecision(
            Intent.CORPUS,
            0.8,
            follow_up,
            individual=matches(r"\b(?:each|every)\b"),
            corpus_scope=True,
        )
    return IntentDecision(Intent.FACTUAL, 0.65 if follow_up else 0.75, follow_up)
