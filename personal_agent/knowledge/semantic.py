"""Exact cosine KNN over eligible per-request L1 vectors, using FAISS and NumPy."""
import numpy as np
from .. import config
from ..layered_memory import digest


class SemanticSearch:
    def __init__(self, repository, backend='faiss'):
        self.repository, self.backend = repository, backend
        if backend not in {'faiss','numpy'}: raise ValueError('Unknown semantic backend')

    def search(self, user, notes, vector, limit=32):
        if not vector: return []
        query = np.asarray(vector, dtype=np.float32)
        if query.ndim != 1 or not np.isfinite(query).all() or not np.linalg.norm(query):
            raise ValueError('Invalid query embedding')
        rows = self.repository.embeddings(user, {n['id'] for n in notes}, config.MEMORY_EMBEDDING_MODEL, len(query))
        valid = []
        expected={n['id']:digest(n['text']) for n in notes}
        for row in rows:
            if row['content_hash']!=expected[row['note_id']]:continue
            if not isinstance(row['vector'],bytes) or len(row['vector'])!=4*len(query):continue
            values = np.frombuffer(row['vector'], dtype='<f4').copy()
            if len(values)==len(query) and np.isfinite(values).all() and np.linalg.norm(values): valid.append((row['note_id'],values))
        if not valid: return []
        matrix = np.ascontiguousarray(np.vstack([v for _,v in valid]), dtype=np.float32)
        matrix /= np.linalg.norm(matrix, axis=1, keepdims=True)
        query = np.ascontiguousarray((query / np.linalg.norm(query))[None,:])
        if self.backend == 'faiss':
            import faiss
            index = faiss.IndexFlatIP(len(vector)); index.add(matrix)
            scores, indices = index.search(query, min(limit,len(valid)))
            pairs = [(valid[i][0],float(s)) for i,s in zip(indices[0],scores[0]) if i>=0]
        else:
            scores = (matrix @ query.T).ravel()
            pairs = [(valid[i][0],float(scores[i])) for i in np.argsort(-scores)[:limit]]
        return pairs
