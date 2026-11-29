"""Hybrid retrieval: SQLite FTS5 (BM25) + dense vectors, fused with reciprocal rank fusion.

Two retrievers share one interface (bm25 / vector / hybrid / chunk / expand):

  BookIndex  the full index over book chunks in data/index/ (built locally by the admin's
             ingest; git-ignored because it holds the book's full text)
  PackIndex  packs-only fallback built in memory from the committed data/packs/: one document
             per key idea (our own wording + its short evidence quote + terms + topic title)

get_retriever() returns the best one available and its mode ("full" or "packs-only").
Exercise questions are never searchable: the eval uses them as queries.
Nothing here needs a key or the network (given the embedding model is cached locally).
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np
from rapidfuzz import fuzz, process

from ..config import ROOT
from . import embed
from .translit import is_tamil, phonetic_key

INDEX_DIR = ROOT / "data" / "index"
PACKS_DIR = ROOT / "data" / "packs"
CACHE_DIR = ROOT / "data" / "cache"
SEARCHABLE_TYPES = {"text", "activity", "do-you-know", "figure-caption", "table", "glossary", "example"}
RRF_K = 60

# Tamil function words students say in Latin letters, plus English question words.
TANGLISH_STOP = set("""
enna ennaa yenna epdi eppadi eppdi yeppadi en yen enaku enakku naan nan nee ni unga ungal
avan aval adhu athu idhu ithu inga anga ange inge yaaru yaru edhu ethu ethukku edhukku
pannuradhu pannudhu pannum panna pannu pannuthu pannuvaanga pannradhu panradhu panrathu
pannurathu panuthu aagum aaguthu aagudhu agudhu aaga aana aanaa ana irukku iruku irukkum
irukkudhu irukkuthu irundhu irunthu la le kku ku oda ode mattum dhaan than thaan da di
sollu sollunga sollungo solla puriyala puriyalai puriyudhu theriyala theriyum therila
konjam romba nalla nallaa vandhu vanthu varudhu varuthu poguthu podhu pogudhu ellam
ellaam onnu rendu moonu maadhiri madhiri mathiri patthi pathi paththi kooda koda appo
ippo eppo apram aprom illa illai aama sari ok okay ah aa oh um mm hmm what why how is
are the a an of to in on for and or does do did can will with about explain tell me
which who when where was were be been has have had it its this that these those by from
as at into than then so such some any we you they our your their i my
""".split())

_WORD = re.compile(r"[A-Za-z]+|[஀-௿]+|\d+")


@dataclass
class Hit:
    chunk_id: str
    score: float
    rank: int
    via: dict = field(default_factory=dict)


class _Base:
    """Query analysis shared by both retrievers."""

    mode = "none"
    lexicon: list = []
    model = "e5"

    def _init_lexicon(self, lexicon: list[dict]) -> None:
        self.lexicon = lexicon
        self._lex_keys = [e["key"] for e in lexicon]
        self._lex_ta = {}
        for e in lexicon:
            self._lex_ta.setdefault(e["ta"], e)

    def lookup(self, word: str) -> Optional[dict]:
        """Lexicon entry for a Tamil-script or Tanglish word, or None."""
        if is_tamil(word):
            if word in self._lex_ta:
                return self._lex_ta[word]
            for cut in range(1, 5):  # Tamil case suffixes: இலையில், இலைகள்
                stem = word[:-cut]
                if len(stem) >= 2 and stem in self._lex_ta:
                    return self._lex_ta[stem]
        if not self._lex_keys:
            return None
        key = phonetic_key(word)
        if len(key) < 4:
            return None
        best = process.extractOne(key, self._lex_keys, scorer=fuzz.ratio, score_cutoff=88)
        if not best:
            return None
        entry = self.lexicon[best[2]]
        if word.lower() in entry["en"].lower().split():
            return None  # the English word itself, nothing to translate
        return entry

    def expand(self, query: str) -> dict:
        words = _WORD.findall(query)
        content, mapped = [], []
        for w in words:
            lw = w.lower()
            if lw in TANGLISH_STOP or len(lw) < 2:
                continue
            content.append(lw)
            hit = self.lookup(w)
            if hit and hit not in mapped:
                mapped.append(hit)
        return {"content": content, "mapped": mapped}

    def fts_query(self, query: str) -> str:
        info = self.expand(query)
        terms = list(info["content"])
        for e in info["mapped"]:
            terms.extend(_WORD.findall(e["en"].lower()))
        clean: list[str] = []
        for t in terms:
            t = re.sub(r"[^\w஀-௿]", "", t)
            if t and t not in clean and t not in TANGLISH_STOP:
                clean.append(t)
        return " OR ".join(f'"{t}"' for t in clean)

    def vector_text(self, query: str) -> str:
        info = self.expand(query)
        if info["mapped"]:
            return query + " (" + ", ".join(e["en"] for e in info["mapped"]) + ")"
        return query

    # subclasses provide: docs (id -> doc), _ids (searchable ids), vectors, db
    never_wait = False  # True in the running server: never block a request on loading a model
    def _subjects(self) -> np.ndarray:
        if getattr(self, "_subject", None) is None or len(self._subject) != len(self._ids):
            self._subject = np.array([self.docs[i].get("subject", "science") for i in self._ids])
        return self._subject

    def _mask(self, klass: Optional[int], medium,
              classes: Optional[list[int]] = None, subject: Optional[str] = None) -> Optional[np.ndarray]:
        """medium: one medium or several (the language books are "both")."""
        if klass is None and medium is None and not classes and subject is None:
            return None
        m = np.ones(len(self._ids), dtype=bool)
        if klass is not None:
            m &= self._klass == klass
        if classes:
            m &= np.isin(self._klass, list(classes))
        if medium is not None:
            m &= np.isin(self._medium, [medium] if isinstance(medium, str) else list(medium))
        if subject is not None:
            m &= self._subjects() == subject
        return m

    def bm25(self, query: str, k: int = 10, klass: Optional[int] = None,
             medium=None, classes: Optional[list[int]] = None, subject: Optional[str] = None) -> list[Hit]:
        q = self.fts_query(query)
        if not q:
            return []
        sql = "SELECT chunk_id, bm25(docs_fts) AS s FROM docs_fts WHERE docs_fts MATCH ?"
        args: list = [q]
        if klass is not None:
            sql += " AND klass = ?"
            args.append(str(klass))
        if medium is not None:
            media = [medium] if isinstance(medium, str) else list(medium)
            sql += " AND medium IN (" + ",".join("?" * len(media)) + ")"
            args.extend(media)
        if classes:
            sql += " AND klass IN (" + ",".join("?" * len(classes)) + ")"
            args.extend(str(x) for x in classes)
        sql += " ORDER BY s LIMIT ?"
        args.append(k if subject is None else k * 20)  # other subjects' hits are dropped below
        with self._db_lock:
            try:
                rows = self.db.execute(sql, args).fetchall()
            except sqlite3.OperationalError:
                return []
        if subject is not None:
            rows = [r for r in rows if self.docs.get(r[0], {}).get("subject", "science") == subject][:k]
        return [Hit(cid, -s, i + 1, {"bm25": i + 1}) for i, (cid, s) in enumerate(rows)]

    def vector(self, query: str, k: int = 10, klass: Optional[int] = None,
               medium=None, classes: Optional[list[int]] = None, subject: Optional[str] = None) -> list[Hit]:
        if self.vectors is None or not len(self._ids):
            return []
        if self.never_wait and not embed.ready(self.model):
            embed.warm_in_background(self.model)
            return []  # keyword results now; vectors join once the model has loaded
        q = embed.embed_query(self.model, self.vector_text(query))
        return self.vector_from(q, k, self._mask(klass, medium, classes, subject))

    def vector_from(self, q: np.ndarray, k: int = 10, mask: Optional[np.ndarray] = None) -> list[Hit]:
        sims = self.vectors @ q
        if mask is not None:
            sims = np.where(mask, sims, -2.0)
        k = min(k, int((sims > -2).sum()))
        if k <= 0:
            return []
        top = np.argpartition(-sims, k - 1)[:k]
        top = top[np.argsort(-sims[top])]
        return [Hit(self._ids[i], float(sims[i]), r + 1, {"vec": r + 1, "cos": round(float(sims[i]), 4)})
                for r, i in enumerate(top)]

    def hybrid(self, query: str, k: int = 5, pool: int = 30, klass: Optional[int] = None,
               medium=None, classes: Optional[list[int]] = None, subject: Optional[str] = None) -> list[Hit]:
        """Fused BM25 + vector hits. klass = one class; classes = several (e.g. [8, 7, 6] to
        reach lower classes for prerequisites); medium = "en" | "ta" (or a list, with "both" for
        the language books); subject = science | maths | social | english | tamil."""
        return fuse([self.bm25(query, pool, klass, medium, classes, subject),
                     self.vector(query, pool, klass, medium, classes, subject)], k)

    def search(self, query: str, k: int = 5, *, classes: Optional[list[int]] = None,
               klass: Optional[int] = None, medium: Optional[str] = None) -> list[dict]:
        """Stable retrieval API: hits as plain dicts (see docs/retrieval-api.md)."""
        out = []
        for h in self.hybrid(query, k=k, klass=klass, medium=medium, classes=classes):
            c = self.chunk(h.chunk_id)
            out.append({"chunk_id": c["id"], "score": round(h.score, 5), "cos": h.via.get("cos"),
                        "bm25_rank": h.via.get("bm25"), "vector_rank": h.via.get("vec"),
                        "printed_page": c["printed_page"], "section_id": c["section_id"],
                        "section_path": c["section_path"], "class": c["class"], "term": c.get("term"),
                        "medium": c["medium"], "type": c["type"], "text": c["text"],
                        "index": self.mode})
        return out

    def chunk(self, chunk_id: str) -> dict:
        return self.docs[chunk_id]

    def _build_fts(self, docs: list[dict]) -> None:
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        _create_fts(self.db, docs)
        self._db_lock = threading.Lock()


def _create_fts(db: sqlite3.Connection, docs: list[dict]) -> None:
    db.execute("CREATE VIRTUAL TABLE docs_fts USING fts5(chunk_id UNINDEXED, klass UNINDEXED, "
               "medium UNINDEXED, section, text, tokenize='porter unicode61 remove_diacritics 2')")
    db.executemany("INSERT INTO docs_fts(chunk_id, klass, medium, section, text) VALUES (?,?,?,?,?)",
                   [(d["id"], str(d["class"]), d["medium"], " > ".join(d["section_path"]), d["text"])
                    for d in docs])
    db.commit()


class BookIndex(_Base):
    """Full index over book chunks (data/index/)."""

    mode = "full"

    def __init__(self, index_dir: Path = INDEX_DIR, model: Optional[str] = None):
        self.dir = Path(index_dir)
        self.meta = json.loads((self.dir / "meta.json").read_text(encoding="utf-8"))
        all_chunks = json.loads((self.dir / "chunks.json").read_text(encoding="utf-8"))
        self.docs = {c["id"]: c for c in all_chunks}
        self._ids = [c["id"] for c in all_chunks if c.get("searchable")]
        self._klass = np.array([self.docs[i]["class"] for i in self._ids])
        self._medium = np.array([self.docs[i]["medium"] for i in self._ids])
        self.model = model or self.meta["default_model"]
        vec_path = self.dir / f"vectors-{self.model}.npy"
        self.vectors = np.load(vec_path) if vec_path.exists() else None
        lex_path = self.dir / "lexicon.json"
        self._init_lexicon(json.loads(lex_path.read_text(encoding="utf-8")) if lex_path.exists() else [])
        disk = sqlite3.connect(self.dir / "fts.sqlite")
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        disk.backup(self.db)  # in-memory copy: no file locks, fast
        disk.close()
        self._db_lock = threading.Lock()

    @property
    def chunks(self) -> dict:
        return self.docs


def pack_docs(packs: list[dict]) -> list[dict]:
    """One searchable document per key idea, built only from committed pack fields."""
    docs = []
    for p in packs:
        title = p.get("title_en", "")
        for idea in p.get("key_ideas", []):
            text = f"{title}. {idea['en']} {idea.get('evidence', '')} Terms: {', '.join(idea.get('terms', []))}."
            docs.append({
                "id": idea["id"], "class": p["class"], "medium": "en", "term": p.get("term"),
                "section_id": p["section_id"], "section_path": [f"Unit {p['chapter']} {p.get('chapter_title', '')}", title],
                "printed_page": idea.get("page") or p.get("page"), "type": "key-idea",
                "text": text, "ta": idea.get("ta", ""), "source_chunk": idea.get("chunk_id"),
                "chapter": p["chapter"], "chapter_title": p.get("chapter_title", ""),
            })
    return docs


class PackIndex(_Base):
    """Packs-only fallback for a fresh clone: BM25 + vectors over key ideas, in memory."""

    mode = "packs-only"

    def __init__(self, packs_dir: Path = PACKS_DIR, model: Optional[str] = None,
                 vectors: bool = True, background: bool = False):
        self.dir = Path(packs_dir)
        packs = []
        for p in sorted(self.dir.glob("c*.json")):
            try:
                packs.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        self.packs = packs
        meta_path = self.dir / "meta.json"
        self.meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        self.model = model or self.meta.get("embedding_model", "e5")
        docs = pack_docs(packs)
        self.docs = {d["id"]: d for d in docs}
        self._ids = [d["id"] for d in docs]
        self._klass = np.array([d["class"] for d in docs])
        self._medium = np.array([d["medium"] for d in docs])
        from .build import build_lexicon

        terms = [{**t, "source": t.get("source", "pack"), "book": p.get("book_id")}
                 for p in packs for t in p.get("terms", [])]
        self._init_lexicon(build_lexicon([], terms))
        self._build_fts(docs)
        self.vectors = None
        if vectors and docs:
            if background:  # embedding every idea takes a while: search by keyword meanwhile
                def build() -> None:
                    self.vectors = self._load_vectors(docs)

                self.builder = threading.Thread(target=build, name="pack-vectors", daemon=True)
                self.builder.start()
            else:
                self.vectors = self._load_vectors(docs)

    def _load_vectors(self, docs: list[dict]) -> Optional[np.ndarray]:
        import hashlib

        texts = [d["text"] for d in docs]
        h = hashlib.sha256(json.dumps([self.model, texts]).encode()).hexdigest()[:16]
        path = CACHE_DIR / f"packvec-{self.model}-{h}.npy"
        if path.exists():
            return np.load(path)
        try:
            vecs = embed.embed_passages(self.model, texts)
        except Exception:  # model not available offline: BM25 still works
            return None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            np.save(path, vecs)
        except OSError:
            pass
        return vecs


def fuse(rankings: list[list[Hit]], k: int, rrf_k: int = RRF_K) -> list[Hit]:
    """Reciprocal rank fusion of several ranked lists."""
    scores: dict[str, float] = {}
    via: dict[str, dict] = {}
    for hits in rankings:
        for h in hits:
            scores[h.chunk_id] = scores.get(h.chunk_id, 0.0) + 1.0 / (rrf_k + h.rank)
            via.setdefault(h.chunk_id, {}).update(h.via)
    order = sorted(scores, key=lambda c: -scores[c])[:k]
    return [Hit(c, scores[c], i + 1, via[c]) for i, c in enumerate(order)]


_lock = threading.Lock()
_cache: dict = {}
_serving = False


def serve_without_waiting(on: bool = True) -> None:
    """The running server turns this on; offline builds and the eval wait for vectors."""
    global _serving
    _serving = on


def reset_index() -> None:
    with _lock:
        _cache.clear()


def get_retriever(data_dir: Path = ROOT / "data", prefer: Optional[str] = None):
    """The best available retriever: full index if built, else packs-only, else None."""
    data_dir = Path(data_dir)
    key = (str(data_dir), prefer)
    with _lock:
        if key in _cache:
            return _cache[key]
        r = None
        if prefer != "packs-only" and (data_dir / "index" / "meta.json").exists():
            r = BookIndex(data_dir / "index")
        elif any((data_dir / "packs").glob("c*.json")):
            r = PackIndex(data_dir / "packs", background=_serving)
        if r is not None:
            r.never_wait = _serving
        _cache[key] = r
        return r


def get_index(index_dir: Path = INDEX_DIR) -> Optional[BookIndex]:
    r = get_retriever(Path(index_dir).parent)
    return r if isinstance(r, BookIndex) else None


def build_fts(chunks: list[dict], path: Path) -> None:
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    _create_fts(db, chunks)
    db.execute("INSERT INTO docs_fts(docs_fts) VALUES('optimize')")
    db.commit()
    db.execute("VACUUM")
    db.close()


def embed_text_for(chunk: dict) -> str:
    """What the vector sees: the section path gives short chunks their topic."""
    return " > ".join(chunk["section_path"][-2:]) + ". " + chunk["text"]
