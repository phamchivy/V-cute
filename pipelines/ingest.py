"""Build the product index: products (DATA_PATH) -> bge-m3 embeddings -> Chroma (CHROMA_PATH).

Replaces the old scripts 01_preprocess_data / 02_generate_embeddings / 03_build_index.
Run as a separate job, never on app start:

    python -m pipelines.ingest [--data PATH] [--chroma PATH] [--collection NAME]
"""
from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, Sequence

from app.config import get_settings
from app.data.hygiene import clean_products
from app.data.schema import INDEX_SCHEMA_VERSION, Product, load_products
from pipelines.price_sheet import merge as merge_sheet, read_sheet
from app.logging_setup import setup_logging
from app.rag.chroma_retriever import open_client

log = logging.getLogger("pipelines.ingest")


class EmbedderLike(Protocol):
    name: str

    @property
    def dim(self) -> int: ...

    def encode(self, texts: Sequence[str]) -> list[list[float]]: ...


def build_index(
    products: Sequence[Product],
    embedder: EmbedderLike,
    chroma_path: str | Path,
    collection_name: str,
    batch_size: int = 64,
) -> int:
    """(Re)create the collection from scratch and return the number of indexed products."""
    if not products:
        raise ValueError("no products to index")
    client = open_client(chroma_path)
    if collection_name in {c if isinstance(c, str) else c.name for c in client.list_collections()}:
        client.delete_collection(collection_name)
    collection = client.create_collection(
        name=collection_name,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": embedder.name,
            "embedding_dim": embedder.dim,
            "schema_version": INDEX_SCHEMA_VERSION,
            "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        embedding_function=None,  # we always pass our own embeddings
    )
    for start in range(0, len(products), batch_size):
        batch = products[start : start + batch_size]
        collection.add(
            ids=[p.id for p in batch],
            documents=[p.to_document() for p in batch],
            metadatas=[p.to_metadata() for p in batch],
            embeddings=embedder.encode([p.embedding_text() for p in batch]),
        )
    return collection.count()


def main(argv: Sequence[str] | None = None) -> int:
    settings = get_settings()
    models = settings.models
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", default=str(settings.data_path), help="product file (json or csv)")
    parser.add_argument("--chroma", default=str(settings.chroma_path), help="Chroma directory")
    parser.add_argument("--collection", default=models["retrieval"]["collection"])
    parser.add_argument("--audit", action="store_true", help="print the catalog clean-up changes and exit")
    parser.add_argument("--price-sheet", default=str(settings.price_sheet_path or ""),
                        help="shop price / colour / stock sheet (csv or xlsx), merged before indexing (P1-7)")
    args = parser.parse_args(argv)

    setup_logging(settings.log_level)
    from app.rag.embedder import Embedder  # imports torch; keep out of module import

    t0 = time.monotonic()
    products, changes = clean_products(load_products(args.data))
    if args.price_sheet:
        sheet = Path(args.price_sheet)
        if sheet.is_file():
            products, report = merge_sheet(products, read_sheet(sheet))
            for line in report.lines():
                print(line)
            log.info("price sheet merged", extra={"path": str(sheet), "updated": len(report.updated),
                                                  "unmatched": len(report.unmatched), "ambiguous": len(report.ambiguous)})
        else:
            log.warning("price sheet not found, skipped", extra={"path": str(sheet)})
    if args.audit:
        for change in changes:
            print(change.line())
        print(f"{len(changes)} changes in {len(products)} products")
        return 0
    log.info("catalog cleaned", extra={"changes": len(changes), "products": len(products)})
    emb_cfg = models.get("embedding", {})
    embedder = Embedder(
        settings.embedding_model_path,
        device=settings.embedding_device,
        batch_size=emb_cfg.get("batch_size", 16),
        max_seq_length=emb_cfg.get("max_seq_length", 512),
        normalize=emb_cfg.get("normalize", True),
    )
    count = build_index(products, embedder, args.chroma, args.collection)
    log.info(
        "ingest done",
        extra={
            "products": len(products),
            "indexed": count,
            "collection": args.collection,
            "chroma_path": args.chroma,
            "data_path": args.data,
            "latency_ms": int((time.monotonic() - t0) * 1000),
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
