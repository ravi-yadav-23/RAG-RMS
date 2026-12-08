"""
ingestion/embedder.py

Main ingestion entry point.

Usage (CLI):
    python -m ingestion.embedder --folder documents/
    python -m ingestion.embedder --file documents/hostel/hostel_policy_2026.pdf
    python -m ingestion.embedder --folder documents/ --reset   # clear DB first

What it does:
    1. Walks the documents folder
    2. Loads each file using loader.py
    3. Chunks text using chunker.py
    4. Tags chunks with metadata using metadata.py
    5. Generates embeddings using sentence-transformers (local, free)
    6. Stores in ChromaDB (local disk, persistent)
    7. Skips files already in the DB (deduplication via doc_hash)
"""

import argparse
import os
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Add project root to sys.path for clean imports
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from tqdm import tqdm

import config
from ingestion.loader import load_document
from ingestion.chunker import chunk_text
from ingestion.metadata import build_chunk_metadata


# ─────────────────────────────────────────────────────────────────────────────
# Supported file extensions
# ─────────────────────────────────────────────────────────────────────────────
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".html", ".htm", ".txt"}


import logging
from threading import Lock

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# ChromaDB + Embedding model (lazy-loaded thread-safe singletons)
# ─────────────────────────────────────────────────────────────────────────────

_chroma_client = None
_collection = None
_embed_model = None

_chroma_lock = Lock()
_embed_lock = Lock()


def get_collection():
    """Return (or create) the ChromaDB collection."""
    global _chroma_client, _collection
    if _collection is None:
        with _chroma_lock:
            if _collection is None:
                _chroma_client = chromadb.PersistentClient(
                    path=config.CHROMA_PERSIST_DIR,
                )
                _collection = _chroma_client.get_or_create_collection(
                    name=config.CHROMA_COLLECTION,
                    metadata={"hnsw:space": "cosine"},
                )
    return _collection


def get_embed_model() -> SentenceTransformer:
    """Return (or load) the local embedding model."""
    global _embed_model
    if _embed_model is None:
        with _embed_lock:
            if _embed_model is None:
                logger.info("[EMBED] Loading embedding model: %s", config.EMBEDDING_MODEL)
                _embed_model = SentenceTransformer(config.EMBEDDING_MODEL)
                logger.info("[EMBED] Embedding model loaded successfully.")
    return _embed_model



def _token_counter(model: SentenceTransformer):
    """Count tokens exactly as the embedding model will see them (without special tokens)."""
    tokenizer = model.tokenizer

    def count(text: str) -> int:
        return len(tokenizer(text, add_special_tokens=False, truncation=False, verbose=False)["input_ids"])

    return count


# ─────────────────────────────────────────────────────────────────────────────
# Core ingestion functions
# ─────────────────────────────────────────────────────────────────────────────

def ingest_file(file_path: str, folder_hint: str = None) -> dict:
    """
    Ingest a single file into ChromaDB.

    Returns a status dict:
    {
        "file": str,
        "status": "ingested" | "skipped" | "error",
        "chunks": int,
        "reason": str | None,
    }
    """
    path = Path(file_path)

    # 1. Load document
    try:
        doc_info = load_document(file_path)
    except Exception as e:
        return {"file": str(path.name), "status": "error", "chunks": 0, "reason": str(e)}

    if doc_info is None:
        return {"file": str(path.name), "status": "skipped", "chunks": 0, "reason": "unsupported format"}

    if not doc_info["text"].strip():
        return {"file": str(path.name), "status": "skipped", "chunks": 0, "reason": "empty text after extraction"}

    # 2. Deduplication — check if doc_hash already in DB
    collection = get_collection()
    existing = collection.get(where={"doc_hash": doc_info["doc_hash"]}, limit=1)
    if existing["ids"]:
        return {"file": str(path.name), "status": "skipped", "chunks": 0, "reason": "already ingested (same hash)"}

    # 3. Chunk with Contextual Prepending (Anthropic Pattern)
    from ingestion.metadata import _infer_doc_name, _infer_category
    doc_name = _infer_doc_name(doc_info["file_name"])
    category = _infer_category(doc_info["file_name"], doc_info["file_path"], folder_hint)
    context_header = f"[Document: {doc_name} | Category: {category}]"

    model = get_embed_model()
    chunks = chunk_text(
        doc_info["text"],
        max_tokens=min(config.CHUNK_MAX_TOKENS, model.max_seq_length or config.CHUNK_MAX_TOKENS),
        overlap_tokens=config.CHUNK_OVERLAP_TOKENS,
        context_header=context_header,
        count_tokens=_token_counter(model),
    )
    if not chunks:
        return {"file": str(path.name), "status": "skipped", "chunks": 0, "reason": "no valid chunks produced"}


    # 4. Embed
    embeddings = model.encode(chunks, show_progress_bar=False, batch_size=32).tolist()

    # 5. Build metadata + IDs
    metadatas = [
        build_chunk_metadata(i, doc_info, folder_hint)
        for i in range(len(chunks))
    ]
    ids = [f"{doc_info['doc_hash']}_{i}" for i in range(len(chunks))]

    # 6. Store in ChromaDB
    collection.add(
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas,
        ids=ids,
    )

    return {"file": str(path.name), "status": "ingested", "chunks": len(chunks), "reason": None}


def ingest_folder(folder_path: str) -> list[dict]:
    """
    Recursively ingest all supported documents in a folder.
    The immediate subfolder name is used as the category hint.

    Returns a list of status dicts from ingest_file().
    """
    root = Path(folder_path)
    if not root.exists():
        raise FileNotFoundError(f"Folder not found: {folder_path}")

    files = [
        f for f in root.rglob("*")
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    ]

    if not files:
        print(f"[EMBED] No supported files found in {folder_path}")
        return []

    print(f"[EMBED] Found {len(files)} files to process...")
    results = []

    for file_path in tqdm(files, desc="Ingesting documents"):
        # Use the immediate subfolder relative to the documents root as hint
        try:
            relative = file_path.relative_to(root)
            folder_hint = relative.parts[0] if len(relative.parts) > 1 else None
        except ValueError:
            folder_hint = None

        result = ingest_file(str(file_path), folder_hint=folder_hint)
        results.append(result)

        status_icon = "[OK]" if result["status"] == "ingested" else ("[SKIP]" if result["status"] == "skipped" else "[ERROR]")
        print(f"  {status_icon} {result['file']} -> {result['status']} ({result['chunks']} chunks){' | ' + result['reason'] if result['reason'] else ''}")

    return results


def reset_collection() -> None:
    """Delete and recreate the ChromaDB collection (USE WITH CAUTION)."""
    global _chroma_client, _collection
    client = chromadb.PersistentClient(path=config.CHROMA_PERSIST_DIR)
    try:
        client.delete_collection(config.CHROMA_COLLECTION)
        print(f"[EMBED] Collection '{config.CHROMA_COLLECTION}' deleted.")
    except Exception:
        pass
    _collection = None
    get_collection()
    print(f"[EMBED] Fresh collection '{config.CHROMA_COLLECTION}' created.")


def _print_summary(results: list[dict]) -> None:
    ingested = [r for r in results if r["status"] == "ingested"]
    skipped  = [r for r in results if r["status"] == "skipped"]
    errors   = [r for r in results if r["status"] == "error"]
    total_chunks = sum(r["chunks"] for r in ingested)

    print("\n" + "=" * 50)
    print("INGESTION SUMMARY")
    print("=" * 50)
    print(f"  [OK] Ingested : {len(ingested)} files  ({total_chunks} chunks)")
    print(f"  [SKIP] Skipped: {len(skipped)} files")
    print(f"  [ERROR] Errors: {len(errors)} files")

    if errors:
        print("\nErrors:")
        for e in errors:
            print(f"  {e['file']}: {e['reason']}")


    coll = get_collection()
    print(f"\n  📦 Total chunks in DB: {coll.count()}")
    print("=" * 50)


# ─────────────────────────────────────────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest university documents into ChromaDB")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--folder", type=str, help="Folder to recursively ingest")
    group.add_argument("--file",   type=str, help="Single file to ingest")
    parser.add_argument("--reset", action="store_true", help="Clear DB before ingesting")
    parser.add_argument("-y", "--yes", action="store_true", help="Skip confirmation prompt on reset")
    args = parser.parse_args()

    if args.reset:
        if not args.yes:
            confirm = input("⚠️  This will DELETE all existing embeddings. Type 'yes' to confirm: ")
            if confirm.strip().lower() != "yes":
                print("Aborted.")
                sys.exit(0)
        reset_collection()

    if args.folder:
        results = ingest_folder(args.folder)
    else:
        result = ingest_file(args.file)
        results = [result]
        print(f"  {'✅' if result['status'] == 'ingested' else '❌'} {result['file']} — {result['status']} ({result['chunks']} chunks)")

    _print_summary(results)
