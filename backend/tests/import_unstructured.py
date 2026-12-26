import asyncio
import sys
import os
import glob

sys.path.insert(0, r"C:\projects\interview_agent\backend\src")
os.chdir(r"C:\projects\interview_agent\backend")

from interview_agent.core.llm_client import LLMClient
from interview_agent.core.rag_store import RagStore
from interview_agent.ingestion.importer import Importer


async def main():
    data_dir = r"C:\projects\interview_agent\unstructed_data"
    exclude = "项目相关问答.txt"

    files = [
        f for f in glob.glob(os.path.join(data_dir, "*.txt"))
        if os.path.basename(f) != exclude
    ]

    print(f"Found {len(files)} files to import (excluding '{exclude}'):")
    for f in files:
        print(f"  - {os.path.basename(f)}")

    llm = LLMClient()
    rag = RagStore()
    importer = Importer(llm, rag)

    for file_path in files:
        name = os.path.basename(file_path)
        print(f"\n{'='*60}")
        print(f"Importing: {name}")
        print(f"{'='*60}")

        result = await importer.import_file(file_path)
        print(f"  Type: {result.doc_type}")
        print(f"  Conversations: {result.conversations_found}")
        print(f"  Sections: {result.sections_found}")
        print(f"  Stored: {result.summaries_stored}")
        if result.errors:
            print(f"  Errors: {result.errors}")
        print(f"  Success: {result.success}")

    print(f"\n{'='*60}")
    print("All imports complete!")
    stats = rag.get_stats()
    print(f"RAG stats: {stats}")
    print(f"{'='*60}")


if __name__ == "__main__":
    asyncio.run(main())
