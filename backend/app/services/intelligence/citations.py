"""Normalize provider citation spelling without assigning new evidence."""

import re

_LABEL = r"(?:source\s*[:#]?\s*\d+|e\s*\d+)"
_GROUP = re.compile(rf"\[\s*({_LABEL}(?:\s*[,;]\s*{_LABEL})*)\s*\]", re.I)
_NUMBER = re.compile(r"\d+")
REFERENCE = re.compile(r"\[(Source \d+|E\d+)\]")


def normalize_citations(text: str) -> str:
    def normalize(match: re.Match[str]) -> str:
        labels = re.split(r"\s*[,;]\s*", match[1])
        return " ".join(
            f"[{'Source ' if label.casefold().startswith('source') else 'E'}"
            f"{_NUMBER.search(label)[0]}]"
            for label in labels
        )

    return _GROUP.sub(normalize, text)


def replace_document_ids(text: str, filenames: dict[str, str]) -> str:
    for document_id, filename in filenames.items():
        if len(document_id) >= 12:
            text = re.sub(
                rf"(?<![\w-]){re.escape(document_id)}(?![\w-])",
                lambda _, name=filename: name,
                text,
            )
    return text
