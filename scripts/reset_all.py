import os
import shutil
import sqlite3
from pathlib import Path

def reset_all():
    base_dir = Path(__file__).parent.parent
    
    # 1. Clear sqlite db
    db_path = base_dir / "data" / "agentic_rag.db"
    if db_path.exists():
        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            # Get all tables
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
            tables = cursor.fetchall()
            for table in tables:
                table_name = table[0]
                cursor.execute(f"DELETE FROM {table_name}")
            conn.commit()
            conn.close()
            print(f"Cleared tables in {db_path}")
        except Exception as e:
            print(f"Failed to clear db: {e}")

    # 2. Clear chroma
    chroma_path = base_dir / "data" / "chroma"
    if chroma_path.exists() and chroma_path.is_dir():
        shutil.rmtree(chroma_path)
        print(f"Deleted {chroma_path}")

    # 3. Clear BM25 index
    bm25_path = base_dir / "data" / "bm25_index.pkl"
    if bm25_path.exists():
        bm25_path.unlink()
        print(f"Deleted {bm25_path}")

    # 4. Clear raw docs
    raw_docs_path = base_dir / "data" / "raw_docs"
    if raw_docs_path.exists() and raw_docs_path.is_dir():
        for item in raw_docs_path.iterdir():
            if item.is_dir():
                shutil.rmtree(item)
            elif item.is_file():
                item.unlink()
        print(f"Cleared contents of {raw_docs_path}")

    # 5. Clear logs
    logs_path = base_dir / "logs"
    if logs_path.exists() and logs_path.is_dir():
        for item in logs_path.iterdir():
            if item.is_file():
                item.unlink()
        print(f"Cleared contents of {logs_path}")

if __name__ == "__main__":
    reset_all()
