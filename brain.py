"""
ChromaDB Brain Manager — CreatorBrain
Persistent semantic memory for the Creator Growth Intelligence System.
"""

import os
import uuid
from pathlib import Path
from typing import Optional

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer


# ---------------------------------------------------------------------------
# Embedding Function (SentenceTransformers → ChromaDB interface)
# ---------------------------------------------------------------------------

class STEmbeddingFunction(chromadb.EmbeddingFunction):
    """
    Wraps a SentenceTransformer model as a ChromaDB EmbeddingFunction.
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)

    def __call__(self, input: list[str]) -> list[list[float]]:
        embeddings = self.model.encode(input, normalize_embeddings=True)
        return embeddings.tolist()


# ---------------------------------------------------------------------------
# CreatorBrain
# ---------------------------------------------------------------------------

class CreatorBrain:
    """
    Persistent ChromaDB brain for semantic indexing and retrieval of
    creator corpus documents (transcripts, scripts, strategy notes, etc.)

    Usage:
        brain = CreatorBrain(db_path="/path/to/chroma_db")
        brain.ingest_corpus("/path/to/corpus/")
        results = brain.query("AI automation systems that generate income")
        print(brain.count(), "documents indexed")
    """

    DEFAULT_COLLECTION = "creator_corpus"
    DEFAULT_MODEL = "all-MiniLM-L6-v2"
    CHUNK_SIZE = 400          # characters per chunk
    CHUNK_OVERLAP = 80        # overlap between consecutive chunks

    def __init__(
        self,
        db_path: str = "chroma_db",
        model_name: Optional[str] = None,
        collection_name: str = DEFAULT_COLLECTION,
    ):
        """
        Initialize the brain with a persistent ChromaDB client.

        Args:
            db_path: Directory for the ChromaDB persistence files.
            model_name: SentenceTransformer model name or path.
            collection_name: Name of the ChromaDB collection.
        """
        self.db_path = str(db_path)
        self.model_name = model_name or self.DEFAULT_MODEL
        self.collection_name = collection_name

        # Create persistent ChromaDB client
        Path(self.db_path).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=self.db_path,
            settings=Settings(anonymized_telemetry=False),
        )

        # Embedding function
        self._embed_fn = STEmbeddingFunction(self.model_name)

        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=self._embed_fn,
            metadata={"hnsw:space": "cosine"},
        )

        print(
            f"[CreatorBrain] Initialized | db={self.db_path} | "
            f"collection={self.collection_name} | "
            f"docs={self.collection.count()}"
        )

    # -----------------------------------------------------------------------
    # Text Chunking
    # -----------------------------------------------------------------------

    def _chunk_text(self, text: str) -> list[str]:
        """
        Split text into overlapping chunks of CHUNK_SIZE characters.
        Returns list of chunk strings.
        """
        chunks = []
        start = 0
        text_len = len(text)

        while start < text_len:
            end = min(start + self.CHUNK_SIZE, text_len)
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            start += self.CHUNK_SIZE - self.CHUNK_OVERLAP

        return chunks

    # -----------------------------------------------------------------------
    # Corpus Ingestion
    # -----------------------------------------------------------------------

    def ingest_corpus(
        self,
        corpus_dir: str,
        extensions: tuple[str, ...] = (".txt", ".md"),
        batch_size: int = 50,
    ) -> int:
        """
        Walk corpus_dir, chunk all matching text files, embed and upsert
        into ChromaDB.

        Args:
            corpus_dir: Directory containing .txt / .md files.
            extensions: File extensions to process.
            batch_size: ChromaDB upsert batch size.

        Returns:
            Total number of chunks upserted.
        """
        corpus_dir = Path(corpus_dir)
        if not corpus_dir.exists():
            print(f"[CreatorBrain] Corpus directory not found: {corpus_dir}")
            return 0

        all_docs = []
        all_ids = []
        all_metas = []
        total_files = 0

        for ext in extensions:
            for filepath in sorted(corpus_dir.rglob(f"*{ext}")):
                try:
                    text = filepath.read_text(encoding="utf-8", errors="ignore")
                except Exception as e:
                    print(f"[CreatorBrain] Cannot read {filepath}: {e}")
                    continue

                chunks = self._chunk_text(text)
                total_files += 1

                for i, chunk in enumerate(chunks):
                    chunk_id = f"{filepath.stem}__chunk_{i:04d}"
                    all_docs.append(chunk)
                    all_ids.append(chunk_id)
                    all_metas.append({
                        "source_file": str(filepath.name),
                        "chunk_index": i,
                        "total_chunks": len(chunks),
                    })

        if not all_docs:
            print(f"[CreatorBrain] No documents found in {corpus_dir}")
            return 0

        # Upsert in batches
        total_upserted = 0
        for i in range(0, len(all_docs), batch_size):
            batch_docs = all_docs[i:i + batch_size]
            batch_ids = all_ids[i:i + batch_size]
            batch_metas = all_metas[i:i + batch_size]

            self.collection.upsert(
                documents=batch_docs,
                ids=batch_ids,
                metadatas=batch_metas,
            )
            total_upserted += len(batch_docs)

        print(
            f"[CreatorBrain] Ingested {total_files} files | "
            f"{total_upserted} chunks upserted | "
            f"collection total: {self.collection.count()}"
        )
        return total_upserted

    # -----------------------------------------------------------------------
    # Query
    # -----------------------------------------------------------------------

    def query(
        self,
        text: str,
        n_results: int = 3,
        include_metadata: bool = True,
    ) -> dict:
        """
        Semantic similarity search against the corpus.

        Args:
            text: Query text.
            n_results: Number of results to return.
            include_metadata: Whether to include source metadata.

        Returns:
            Dict with keys: distances, documents, metadatas (if requested).
        """
        if self.collection.count() == 0:
            return {"distances": [[]], "documents": [[]], "metadatas": [[]]}

        n = min(n_results, self.collection.count())
        include = ["distances", "documents"]
        if include_metadata:
            include.append("metadatas")

        results = self.collection.query(
            query_texts=[text],
            n_results=n,
            include=include,
        )

        return {
            "distances": results.get("distances", [[]])[0],
            "documents": results.get("documents", [[]])[0],
            "metadatas": results.get("metadatas", [[]])[0] if include_metadata else [],
        }

    # -----------------------------------------------------------------------
    # Utilities
    # -----------------------------------------------------------------------

    def count(self) -> int:
        """Return total number of chunks in the collection."""
        return self.collection.count()

    def clear(self):
        """Delete and recreate the collection (destructive — clears all data)."""
        self.client.delete_collection(self.collection_name)
        self.collection = self.client.get_or_create_collection(
            name=self.collection_name,
            embedding_function=self._embed_fn,
            metadata={"hnsw:space": "cosine"},
        )
        print(f"[CreatorBrain] Collection '{self.collection_name}' cleared.")

    def add_document(self, text: str, doc_id: Optional[str] = None, metadata: Optional[dict] = None):
        """
        Add a single document (chunked) to the collection.
        Useful for adding new transcripts or notes on-the-fly.
        """
        doc_id = doc_id or str(uuid.uuid4())
        chunks = self._chunk_text(text)

        docs = []
        ids = []
        metas = []

        for i, chunk in enumerate(chunks):
            docs.append(chunk)
            ids.append(f"{doc_id}__chunk_{i:04d}")
            metas.append({
                "source_file": doc_id,
                "chunk_index": i,
                "total_chunks": len(chunks),
                **(metadata or {}),
            })

        self.collection.upsert(documents=docs, ids=ids, metadatas=metas)
        print(f"[CreatorBrain] Added '{doc_id}': {len(chunks)} chunks.")
        return len(chunks)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    db_path = sys.argv[1] if len(sys.argv) > 1 else "chroma_db"
    corpus = sys.argv[2] if len(sys.argv) > 2 else "corpus"
    query_text = sys.argv[3] if len(sys.argv) > 3 else "AI automation revenue systems"

    brain = CreatorBrain(db_path=db_path)

    if Path(corpus).exists():
        brain.ingest_corpus(corpus)

    print(f"\nTotal documents: {brain.count()}")

    results = brain.query(query_text)
    print(f"\nQuery: '{query_text}'")
    for i, (doc, dist) in enumerate(zip(results["documents"], results["distances"])):
        print(f"  [{i+1}] dist={dist:.4f} | {doc[:100]}...")
