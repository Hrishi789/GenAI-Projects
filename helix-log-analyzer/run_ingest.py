import time
import shutil
from config import CHROMA_PERSIST_DIR
from ingest.repo_loader import load_all_repos
from ingest.chunker import chunk_all_files
from vectorstore.store import index_chunks, get_chroma_client, get_or_create_collection


def run_ingest(fresh: bool = False):
    start = time.time()

    if fresh:
        print("[1/4] Clearing existing vector store...")
        try:
            shutil.rmtree(CHROMA_PERSIST_DIR)
            print("  Cleared.")
        except FileNotFoundError:
            print("  No existing store found.")
    else:
        print("[1/4] Checking existing vector store...")
        try:
            client = get_chroma_client()
            collection = get_or_create_collection(client)
            existing = collection.count()
            if existing > 0:
                print(f"  Found {existing} existing chunks. Use fresh=True to re-index from scratch.")
                print("  Skipping ingestion. To force re-index, run: python run_ingest.py --fresh")
                return
        except Exception:
            pass

    print("[2/4] Loading files from repos...")
    files = load_all_repos()

    print("\n[3/4] Chunking files...")
    chunks = chunk_all_files(files)

    print(f"\n[4/4] Indexing {len(chunks)} chunks into ChromaDB...")
    count = index_chunks(chunks)

    elapsed = time.time() - start
    print(f"\nIngestion complete!")
    print(f"  Chunks indexed: {count}")
    print(f"  Time taken: {elapsed:.1f} seconds")
    print(f"  Store location: {CHROMA_PERSIST_DIR}")


if __name__ == "__main__":
    import sys
    fresh = "--fresh" in sys.argv
    run_ingest(fresh=fresh)