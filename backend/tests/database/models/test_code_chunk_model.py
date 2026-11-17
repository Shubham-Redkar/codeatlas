from pgvector.sqlalchemy import Vector

from app.database.models import CodeChunkRecord


def test_code_chunk_model_embedding_column_schema() -> None:
    column = CodeChunkRecord.__table__.columns.get("embedding")

    assert column is not None
    assert isinstance(column.type, Vector)
    assert column.type.dim == 1024
    assert column.nullable is True
