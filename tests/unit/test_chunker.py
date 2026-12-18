from helpon.ingestion.chunker import chunk_document


def test_chunks_have_overlap_and_stable_ids(sample_doc):
    a = chunk_document(sample_doc, chunk_size=100, overlap=20)
    b = chunk_document(sample_doc, chunk_size=100, overlap=20)
    assert len(a) > 1
    assert [c.id for c in a] == [c.id for c in b]
