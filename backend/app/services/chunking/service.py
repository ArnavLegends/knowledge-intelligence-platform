"""Application-facing chunking service."""

import hashlib
from bisect import bisect_right

from app.services.chunking.chunkers.base import DocumentChunker
from app.services.chunking.chunkers.fixed_size import FixedSizeChunker
from app.services.chunking.models import Chunk
from app.services.documents.models import Document


class ChunkingService:
    """Chunks a normalized Document into ordered Chunk objects."""

    def __init__(self, chunker: DocumentChunker) -> None:
        self._chunker = chunker

    def chunk_document(self, document: Document) -> list[Chunk]:
        """Process a Document and return a list of Chunks."""
        metadata = document.metadata.copy()
        locators = metadata.pop("source_spans", [])
        locator_ends = [end for _, end, _ in locators]
        if isinstance(self._chunker, FixedSizeChunker):
            segments = self._chunker.chunk_with_offsets(document.text)
        else:
            segments = [(None, text) for text in self._chunker.chunk(document.text)]

        chunks = []
        for index, (offset, text) in enumerate(segments):
            # Generate deterministic ID based on document ID and chunk index
            # This ensures re-indexing the same document produces the same chunk IDs
            chunk_hash_input = f"{document.id}:{index}".encode()
            deterministic_id = hashlib.sha256(chunk_hash_input).hexdigest()

            provenance = metadata.copy()
            if offset is not None and locators:
                position = bisect_right(locator_ends, offset)
                if position < len(locators) and locators[position][0] < offset + len(
                    text
                ):
                    provenance.update(locators[position][2])
            chunk = Chunk(
                id=deterministic_id,
                document_id=document.id,
                index=index,
                text=text,
                character_count=len(text),
                metadata=provenance,
            )
            chunks.append(chunk)

        return chunks
