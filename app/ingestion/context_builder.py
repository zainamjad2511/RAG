import re
from app.providers.documentparser.base import TextBlock

def get_asset_context(text_blocks: list[TextBlock], asset_id: str, max_words: int = 100) -> str | None:
    """Scan the text blocks until the asset is found, and return up to `max_words`
    of immediately preceding narrative text to use as context for AI summarization/captioning.
    """
    table_placeholder = f"[TABLE:{asset_id}]"
    figure_placeholder = f"[FIGURE:{asset_id}]"
    
    words_before = []
    
    for block in text_blocks:
        # If the asset is in this block, grab everything before it and stop.
        if table_placeholder in block.text or figure_placeholder in block.text:
            if table_placeholder in block.text:
                preceding_text = block.text.split(table_placeholder)[0]
            else:
                preceding_text = block.text.split(figure_placeholder)[0]
                
            # Filter out any OTHER placeholders in this preceding string
            clean_words = [w for w in preceding_text.split() if not (w.startswith("[TABLE:") or w.startswith("[FIGURE:"))]
            words_before.extend(clean_words)
            break
            
        # If not found yet, add all non-placeholder words from this block
        clean_words = [w for w in block.text.split() if not (w.startswith("[TABLE:") or w.startswith("[FIGURE:"))]
        words_before.extend(clean_words)
        
    if not words_before:
        return None
        
    return " ".join(words_before[-max_words:])
