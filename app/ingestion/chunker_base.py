from abc import ABC, abstractmethod

from app.providers.documentparser.base import ParsedDocument


class Chunker(ABC):
    """Seam 5: parsed document + asset texts -> text chunks. Concrete implementations
    are selected dynamically (e.g., HeadingAwareChunker if the document has heading
    structure, FallbackChunker if it doesn't)."""

    @abstractmethod
    def chunk(self, parsed_document: ParsedDocument, asset_texts: dict[str, str], chunk_size: int | None = None, chunk_overlap: int | None = None) -> list[dict]:
        """Split a ParsedDocument into overlapping text chunks.
        
        Args:
            parsed_document: The parsed document to chunk.
            asset_texts: A dictionary mapping asset IDs to their AI-generated summaries/captions.
                         These will be spliced into the chunk in place of the placeholders.
            chunk_size: Maximum word count per chunk. Defaults to settings.chunk_size.
            chunk_overlap: Overlap word count. Defaults to settings.chunk_overlap.
            
        Returns:
            A list of dicts, where each dict has at least:
                - text: The chunk's text content.
                - table_ids: List of table IDs found in the chunk.
                - figure_ids: List of figure IDs found in the chunk.
                - parent_section_id: (Optional) The heading text enclosing this chunk.
                - page_no: (Optional) The page number this chunk started on.
        """
        raise NotImplementedError
