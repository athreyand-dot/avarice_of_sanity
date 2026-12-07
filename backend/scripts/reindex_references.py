from app.database import SessionLocal
from app.models import ReferenceDocument
from app.reference_embeddings import index_reference_document


def main() -> None:
    with SessionLocal() as db:
        documents = db.query(ReferenceDocument).order_by(ReferenceDocument.id.asc()).all()
        indexed_chunks = 0
        for document in documents:
            indexed_chunks += index_reference_document(
                db,
                document,
                allow_keyword_fallback=False,
            )
            db.commit()
        print(f"Reindexed {len(documents)} reference documents into {indexed_chunks} chunks.")


if __name__ == "__main__":
    main()
