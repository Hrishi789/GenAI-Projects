import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions

from config import CHROMA_PERSIST_DIR, CHROMA_COLLECTION_NAME

EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"

_embedding_fn = None

def get_embedding_function():
    global _embedding_fn
    if _embedding_fn is None:
        _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBEDDING_MODEL_NAME,
        )
    return _embedding_fn


def get_chroma_client() -> chromadb.PersistentClient:
    return chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)


def get_or_create_collection(client: chromadb.PersistentClient):
    return client.get_or_create_collection(
        name=CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
        embedding_function=get_embedding_function(),
    )


def index_chunks(chunks: list) -> int:
    """Embed and store all chunks in ChromaDB. Returns count of indexed chunks."""
    client = get_chroma_client()
    collection = get_or_create_collection(client)

    batch_size = 50
    total_indexed = 0

    for i in range(0, len(chunks), batch_size):
        batch = chunks[i : i + batch_size]
        texts = [c.content for c in batch]
        metadatas = [c.metadata for c in batch]
        ids = [f"chunk_{i + j}" for j in range(len(batch))]

        collection.upsert(
            ids=ids,
            documents=texts,
            metadatas=metadatas,
        )

        total_indexed += len(batch)
        print(f"    Indexed {total_indexed}/{len(chunks)} chunks...")

    print(f"  Indexing complete. Collection size: {collection.count()}")
    return collection.count()

def retrieve(
    query: str,
    n_results: int = 10,
    filter_metadata: dict | None = None,
) -> list[dict]:
    """Retrieve relevant chunks from ChromaDB with optional metadata filtering."""
    client = get_chroma_client()
    collection = get_or_create_collection(client)

    query_params = {
        "query_texts": [query],
        "n_results": n_results,
        "include": ["documents", "metadatas", "distances"],
    }

    if filter_metadata:
        where_clauses = []
        for key, value in filter_metadata.items():
            if value is not None and value != "":
                where_clauses.append({key: {"$eq": value}})

        if len(where_clauses) == 1:
            query_params["where"] = where_clauses[0]
        elif len(where_clauses) > 1:
            query_params["where"] = {"$and": where_clauses}

    results = collection.query(**query_params)

    retrieved = []
    for i in range(len(results["ids"][0])):
        retrieved.append({
            "content": results["documents"][0][i],
            "metadata": results["metadatas"][0][i],
            "distance": results["distances"][0][i],
            "similarity": 1 - results["distances"][0][i],
        })

    return retrieved

def retrieve_for_failure(
    error_message: str,
    component: str | None = None,
    file_type: str | None = None,
    repo: str | None = None,
    n_results: int = 10,
) -> list[dict]:
    """High-level retrieval specifically for deployment failure analysis.
    
    Performs two-pass retrieval:
    1. Filtered by component/file_type if provided (precise)
    2. Broad semantic search (catches related files)
    Then deduplicates and returns combined results.
    """
    all_results = []
    seen_ids = set()

    filters = {}
    if component:
        filters["component"] = component
    if file_type:
        filters["file_type"] = file_type
    if repo:
        filters["repo"] = repo

    if filters:
        filtered_results = retrieve(error_message, n_results=n_results, filter_metadata=filters)
        for r in filtered_results:
            key = r["metadata"].get("source", r["content"][:100])
            if key not in seen_ids:
                seen_ids.add(key)
                r["retrieval_pass"] = "filtered"
                all_results.append(r)

    broad_results = retrieve(error_message, n_results=n_results)
    for r in broad_results:
        key = r["metadata"].get("source", r["content"][:100])
        if key not in seen_ids:
            seen_ids.add(key)
            r["retrieval_pass"] = "broad"
            all_results.append(r)

    all_results.sort(key=lambda x: x["similarity"], reverse=True)
    return all_results[:n_results]