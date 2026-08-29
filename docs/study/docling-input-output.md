# Docling: What Goes In, What Comes Out

Study notes from brainstorming the multi-modal ingestion redesign. Covers Docling's
actual input/output contract before deciding how it fits behind our planned
`DocumentParser` interface.

## The core idea: one unified document model, regardless of input format

Whatever format goes in — PDF, DOCX, PPTX, XLSX, HTML, image, audio — Docling
doesn't hand back a format-specific structure. It converts to **one internal
representation** called `DoclingDocument`. That's the whole point of using it:
downstream code never has to know or care whether the source was a PDF or an
HTML file — it walks the same kind of object either way.

```mermaid
flowchart TB
    subgraph Input["Input — any supported format"]
        PDF[PDF]
        DOCX[DOCX / PPTX / XLSX]
        HTML[HTML]
        IMG[Image]
        AUD[Audio]
    end

    subgraph Backend["1. Format-specific backend"]
        direction LR
        B1[PDF backend<br/>renders pages via pdfium]
        B2[Office backend<br/>parses XML structure]
        B3[HTML backend<br/>parses DOM]
        B4[Image backend]
        B5[ASR backend<br/>Whisper]
    end

    subgraph Models["2. AI models — structure recovery"]
        direction LR
        M1[DocLayNet<br/>layout / region detection]
        M2[TableFormer<br/>table cell structure]
        M3[OCR<br/>scanned pages]
    end

    subgraph Output["3. Unified output"]
        DD["DoclingDocument<br/>(one object model, regardless of input format)"]
    end

    PDF --> B1
    DOCX --> B2
    HTML --> B3
    IMG --> B4
    AUD --> B5

    B1 --> M1
    B4 --> M1
    M1 --> M2
    M1 --> M3
    B2 --> DD
    B3 --> DD
    B5 --> DD
    M2 --> DD
    M3 --> DD
```

## What's actually inside a `DoclingDocument`

Not a blob of text — a sequence of typed **items**, each carrying its own
content and structure. This is what we walk via `doc.iterate_items()`:

| Item type | What it holds |
|---|---|
| `TextItem` | plain text string, plus a label (paragraph, caption, footnote...) |
| `SectionHeaderItem` | heading text + nesting level |
| `TableItem` | a `TableData` object — `num_rows`, `num_cols`, and a list of `table_cells`, each with its text **and** its `start_row_offset`/`end_row_offset`/`start_col_offset`/`end_col_offset` (row/col-spans are structural data, not guesswork) |
| `PictureItem` | an `ImageRef` — actual pixel data (`.pil_image`), only populated if image extraction is explicitly enabled |
| `ListItem` | list entries with nesting |

Every item also carries **provenance** — page number, bounding box on the
page — even though we don't currently use that.

## What we actually do with it

`DoclingPdfParser.parse()` doesn't use Docling's own `export_to_markdown()`
— it walks `iterate_items()` directly, because we need structured access
(real `TableItem.data.table_cells` for our own cleaning logic, real image
bytes from `PictureItem.image`), not a flattened markdown string.

```mermaid
flowchart LR
    File[raw file] --> DC[DocumentConverter.convert]
    DC --> DD[DoclingDocument]
    DD --> IT["iterate_items()"]
    IT -->|TableItem| TH[table_handler.py<br/>clean + structure]
    IT -->|PictureItem| FIG[figure image bytes]
    IT -->|TextItem| TXT[narrative text]
    TH --> PF[ParsedDocument<br/>text + text_blocks + tables + figures]
    FIG --> PF
    TXT --> PF
```

That last box — `ParsedDocument{text, text_blocks, tables, figures}` — is **our** contract,
not Docling's. It's what every downstream step (chunker, reference linker,
context builder) actually depends on. Docling's job ends at producing
`DoclingDocument`; everything from there is our own extraction/normalization
logic sitting on top of it.

This is the key seam boundary for the `DocumentParser` interface: the ABC's
job is "take a raw file, return `ParsedDocument`" — *how* it gets there
(Docling walking `iterate_items()`, or an entirely different tool for audio)
is fully hidden behind that contract.

---

*Next: how Docling's table structure recovery (TableFormer) actually works,
and/or what a clean `DocumentParser` interface signature should look like
given this.*
