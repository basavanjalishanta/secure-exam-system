"""
Integration tests using Flask test client (no network needed).
Tests all the new features:
  1. Custom Pattern CRUD via API
  2. Paper generation independent of answer keys
  3. Separate answer key generation endpoint

Run from backend directory:
    python tests/test_integration_new_features.py
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Mock MongoDB before importing app so no real DB needed
from unittest.mock import MagicMock, patch
from bson import ObjectId
from datetime import datetime, timezone

# ── Mock DB collections ───────────────────────────────────────────────────────
_SUBJECT_ID = str(ObjectId())
_USER_ID = str(ObjectId())
_NOW = datetime.now(timezone.utc)

MOCK_SUBJECT = {
    "_id": ObjectId(_SUBJECT_ID),
    "name": "Data Structures",
    "code": "CS301",
    "semester": 3,
    "units": [{"unit": i, "title": f"Unit {i}"} for i in range(1, 6)],
    "selected_pattern": None,
    "pattern_analysis": None,
}

MOCK_USER = {
    "_id": ObjectId(_USER_ID),
    "name": "Test Admin",
    "email": "admin@example.edu",
    "role": "admin",
    "active": True,
    "created_at": _NOW,
}

MOCK_TOKEN = "test.jwt.token"

results = []

def step(name, ok, detail=""):
    icon = "✓" if ok else "✗"
    results.append((ok, name, detail))
    print(f"  {icon} {name}" + (f": {detail}" if detail else ""))


# ── Build Flask test app ───────────────────────────────────────────────────────

def build_test_app():
    """Create Flask app with mocked DB and auth."""
    import models.db as db_module
    from app import create_app

    app = create_app()
    app.config["TESTING"] = True

    # Mock JWT verification so every request is "authenticated"
    import utils.security as sec

    def mock_jwt_required(f):
        from functools import wraps
        from flask import g
        @wraps(f)
        def decorated(*args, **kwargs):
            g.current_user = MOCK_USER
            return f(*args, **kwargs)
        return decorated

    def mock_lecturer_required(f):
        return mock_jwt_required(f)

    sec.jwt_required = mock_jwt_required
    sec.lecturer_required = mock_lecturer_required

    # Reload blueprints with new decorators
    # (They're already loaded; patching at import-time won't work retroactively.
    # Instead, patch g.current_user via before_request.)
    @app.before_request
    def inject_user():
        from flask import g
        g.current_user = MOCK_USER

    return app


# ── Mock MongoDB collections as in-memory stores ─────────────────────────────

class InMemoryCollection:
    """Minimal MongoDB collection mock using a list."""
    def __init__(self, name="col"):
        self.name = name
        self._docs = []

    def find_one(self, query, *args, **kwargs):
        for doc in self._docs:
            if self._matches(doc, query):
                return doc
        return None

    def find(self, query=None, *args, **kwargs):
        query = query or {}
        return _Cursor([d for d in self._docs if self._matches(d, query)])

    def insert_one(self, doc):
        if "_id" not in doc:
            doc["_id"] = ObjectId()
        self._docs.append(doc)
        r = MagicMock()
        r.inserted_id = doc["_id"]
        return r

    def update_one(self, query, update, *args, **kwargs):
        for doc in self._docs:
            if self._matches(doc, query):
                if "$set" in update:
                    self._deep_set(doc, update["$set"])
                if "$inc" in update:
                    for k, v in update["$inc"].items():
                        doc[k] = doc.get(k, 0) + v
                if "$addToSet" in update:
                    for k, v in update["$addToSet"].items():
                        if k not in doc:
                            doc[k] = []
                        if v not in doc[k]:
                            doc[k].append(v)
                break

    def delete_one(self, query):
        for i, doc in enumerate(self._docs):
            if self._matches(doc, query):
                self._docs.pop(i)
                return

    def create_index(self, *a, **k):
        pass

    def _matches(self, doc, query):
        for k, v in query.items():
            if k == "$or":
                if not any(self._matches(doc, sub) for sub in v):
                    return False
            elif k == "_id" and isinstance(v, ObjectId):
                if doc.get("_id") != v:
                    return False
            else:
                if doc.get(k) != v:
                    return False
        return True

    def _deep_set(self, doc, fields):
        for k, v in fields.items():
            # Support nested "a.b" keys
            parts = k.split(".")
            cur = doc
            for part in parts[:-1]:
                cur = cur.setdefault(part, {})
            cur[parts[-1]] = v


class _Cursor(list):
    def sort(self, *a, **k):
        return self


# ── Setup all collections ─────────────────────────────────────────────────────

subjects_col = InMemoryCollection("subjects")
users_col = InMemoryCollection("users")
exam_patterns_col = InMemoryCollection("exam_patterns")
question_papers_col = InMemoryCollection("question_papers")
question_bank_col = InMemoryCollection("question_bank")
chunks_col = InMemoryCollection("chunks")
audit_logs_col = InMemoryCollection("audit_logs")
generation_jobs_col = InMemoryCollection("generation_jobs")

# Pre-populate
MOCK_SUBJECT_DOC = dict(MOCK_SUBJECT)
subjects_col._docs.append(MOCK_SUBJECT_DOC)
users_col._docs.append(dict(MOCK_USER))

# ── Patch imports ─────────────────────────────────────────────────────────────

import models.db as db_module
db_module.subjects = lambda: subjects_col
db_module.users = lambda: users_col
db_module.exam_patterns = lambda: exam_patterns_col
db_module.question_papers = lambda: question_papers_col
db_module.question_bank = lambda: question_bank_col
db_module.chunks = lambda: chunks_col
db_module.audit_logs = lambda: audit_logs_col
db_module.generation_jobs = lambda: generation_jobs_col
db_module.ensure_indexes = lambda: None

# Patch rag_service (to avoid embedding calls)
import services.rag_service as rag
rag.is_duplicate = lambda subject_id, text: (False, 0.0, None)
rag.embed_text = lambda text: [0.0] * 768

# Patch audit log
import utils.audit as audit_module
audit_module.log_action = lambda *a, **k: None

# Now build app
from app import create_app

app = create_app()
app.config["TESTING"] = True

# Inject user for all requests
@app.before_request
def _inject():
    from flask import g
    g.current_user = MOCK_USER

client = app.test_client()

# ── Run Tests ─────────────────────────────────────────────────────────────────

print("\n=== Integration Tests: SecureExam New Features (Flask Test Client) ===\n")

# Generate a real JWT token for the mock admin user
from utils.security import create_access_token
TOKEN = create_access_token(MOCK_USER)
AUTH_HEADERS = {"Authorization": f"Bearer {TOKEN}"}

# ── 1. Predefined patterns load ───────────────────────────────────────────────
print("1. Predefined patterns")
r = client.get("/api/pattern/defaults")
data = json.loads(r.data)
step("GET /pattern/defaults returns 200", r.status_code == 200, f"HTTP {r.status_code}")
step("Returns at least 8 predefined patterns", len(data.get("patterns", [])) >= 8,
     f"{len(data.get('patterns', []))} patterns returned")

defaults = data.get("patterns", [])

# ── 2. Custom Pattern CRUD ────────────────────────────────────────────────────
print("\n2. Custom Pattern CRUD")

CUSTOM_PAYLOAD = {
    "name": "Custom VTU 100 (6+6+8)",
    "description": "My custom pattern with 5 units",
    "total_marks": 100,
    "units": 5,
    "format": "unit_or",
    "sub_parts": [6, 6, 8],
    "marks_per_question": 20,
    "or_choice": True,
    "num_or_choices": 1,
    "instructions": "Answer all questions from each unit.",
    "sections": [
        {"section": "Unit-I",   "count": 2, "marks_each": 20, "total": 20},
        {"section": "Unit-II",  "count": 2, "marks_each": 20, "total": 20},
        {"section": "Unit-III", "count": 2, "marks_each": 20, "total": 20},
        {"section": "Unit-IV",  "count": 2, "marks_each": 20, "total": 20},
        {"section": "Unit-V",   "count": 2, "marks_each": 20, "total": 20},
    ],
    "subject_id": _SUBJECT_ID,
}

# Create
r = client.post("/api/pattern/custom", json=CUSTOM_PAYLOAD)
d = json.loads(r.data)
step("Create custom pattern (100 marks, 5 units)", r.status_code == 201,
     d.get("pattern", {}).get("name", d.get("error", "")))
pattern_id = d.get("pattern", {}).get("id")

# Verify marks distribution saved
if pattern_id:
    r2 = client.get(f"/api/pattern/custom/{pattern_id}")
    p = json.loads(r2.data).get("pattern", {})
    sp_ok = p.get("sub_parts") == [6, 6, 8]
    tm_ok = p.get("total_marks") == 100
    units_ok = p.get("units") == 5
    step("Marks distribution saved correctly (sub_parts, total_marks, units)",
         sp_ok and tm_ok and units_ok,
         f"sub_parts={p.get('sub_parts')} total={p.get('total_marks')} units={p.get('units')}")

# List
r = client.get("/api/pattern/custom")
patterns = json.loads(r.data).get("patterns", [])
step("Custom pattern appears in list", any(p.get("id") == pattern_id for p in patterns),
     f"{len(patterns)} total patterns")

# Edit
if pattern_id:
    edit_payload = {**CUSTOM_PAYLOAD, "name": "Custom VTU 100 EDITED", "description": "Edited"}
    r = client.put(f"/api/pattern/custom/{pattern_id}", json=edit_payload)
    d2 = json.loads(r.data)
    step("Edit custom pattern", r.status_code == 200,
         d2.get("pattern", {}).get("name", d2.get("error", "")))

# Duplicate
dup_id = None
if pattern_id:
    r = client.post(f"/api/pattern/custom/{pattern_id}/duplicate")
    d3 = json.loads(r.data)
    dup_id = d3.get("id")
    step("Duplicate custom pattern", r.status_code == 201, d3.get("name", d3.get("error", "")))

# Delete duplicate
if dup_id:
    r = client.delete(f"/api/pattern/custom/{dup_id}")
    step("Delete duplicated pattern", r.status_code == 200, json.loads(r.data).get("message", ""))

# Delete original
if pattern_id:
    r = client.delete(f"/api/pattern/custom/{pattern_id}")
    step("Delete original custom pattern", r.status_code == 200)
    r2 = client.get(f"/api/pattern/custom/{pattern_id}")
    step("Deleted pattern returns 404", r2.status_code == 404, f"HTTP {r2.status_code}")

# ── 3. Pattern selection (predefined) ─────────────────────────────────────────
print("\n3. Predefined pattern selection")
if defaults:
    r = client.post("/api/pattern/select",
                    json={"subject_id": _SUBJECT_ID, "mode": "manual", "pattern": defaults[0]})
    d = json.loads(r.data)
    step("Select predefined pattern", r.status_code == 200,
         d.get("pattern", {}).get("name", d.get("error", "")))

# ── 4. Custom pattern → select → paper generation ─────────────────────────────
print("\n4. Custom pattern for paper generation")
r = client.post("/api/pattern/custom", json=CUSTOM_PAYLOAD)
pat_obj = json.loads(r.data).get("pattern", {})
pat_id_for_paper = pat_obj.get("id")
step("Re-create custom pattern for paper", r.status_code == 201, pat_obj.get("name", ""))
if pat_id_for_paper:
    r2 = client.post("/api/pattern/select",
                     json={"subject_id": _SUBJECT_ID, "mode": "manual", "pattern": pat_obj})
    d2 = json.loads(r2.data)
    step("Select custom pattern via /pattern/select", r2.status_code == 200,
         d2.get("pattern", {}).get("name", d2.get("error", "")))

# ── 5. CORE FIX: Paper generation without answer keys ─────────────────────────
print("\n5. Paper generation WITHOUT answer keys (must succeed)")

QUESTIONS_NO_ANSWERS = [
    {"question": "Explain recursion with an example.", "unit": 1, "marks": 6,
     "difficulty": "Medium", "bloom_level": "Understand", "question_type": "Theory",
     "topic": "Recursion", "section": "Unit-I", "full_question_num": 1,
     "sub_part": "a", "is_or": False},
    {"question": "Describe stack data structure operations.", "unit": 1, "marks": 6,
     "difficulty": "Easy", "bloom_level": "Remember", "question_type": "Theory",
     "topic": "Stack", "section": "Unit-I", "full_question_num": 1,
     "sub_part": "b", "is_or": False},
    {"question": "Analyze the time complexity of merge sort.", "unit": 1, "marks": 8,
     "difficulty": "Hard", "bloom_level": "Analyze", "question_type": "Analytical",
     "topic": "Merge Sort", "section": "Unit-I", "full_question_num": 1,
     "sub_part": "c", "is_or": False},
]

r = client.post("/api/papers/generate", json={
    "subject_id": _SUBJECT_ID,
    "pattern": defaults[0] if defaults else pat_obj,
    "questions": QUESTIONS_NO_ANSWERS,
    "meta": {
        "college_name": "Test College",
        "exam_name": "Test Exam",
        "date": "2026-11-21",
        "time": "3 Hours",
        "instructions": ["Answer all questions"],
    },
})
d = json.loads(r.data)
paper_created = r.status_code == 201
step("Paper creation WITHOUT answers returns 201", paper_created,
     f"HTTP {r.status_code}: {d.get('paper', {}).get('id', d.get('error', ''))[:60]}")
paper_id = d.get("paper", {}).get("id") if paper_created else None
step("answer_key_generated is False in response",
     paper_created and d.get("paper", {}).get("answer_key_generated") == False,
     str(d.get("paper", {}).get("answer_key_generated")) if paper_created else "N/A")
step("missing_answer_count equals question count",
     paper_created and d.get("paper", {}).get("missing_answer_count") == len(QUESTIONS_NO_ANSWERS),
     str(d.get("paper", {}).get("missing_answer_count")) if paper_created else "N/A")
step("Paper encryption.paper present",
     paper_created and d.get("paper", {}).get("encryption", {}).get("paper") is not None,
     "yes" if paper_created else "N/A")
step("encryption.answer_key is None (not generated)",
     paper_created and d.get("paper", {}).get("encryption", {}).get("answer_key") is None,
     str(d.get("paper", {}).get("encryption", {}).get("answer_key")) if paper_created else "N/A")

# ── 6. Paper is in DB ─────────────────────────────────────────────────────────
print("\n6. Paper persists in DB")
if paper_id:
    r = client.get(f"/api/papers/{paper_id}")
    d = json.loads(r.data)
    step("GET /papers/{id} returns 200", r.status_code == 200, f"HTTP {r.status_code}")
    step("Paper has correct question count",
         d.get("paper", {}).get("question_count") == len(QUESTIONS_NO_ANSWERS),
         str(d.get("paper", {}).get("question_count")))

# ── 7. Answer key blocked without answers ─────────────────────────────────────
print("\n7. Answer key endpoint blocked when answers missing")
if paper_id:
    r = client.post(f"/api/papers/{paper_id}/answer-key", json={"questions": QUESTIONS_NO_ANSWERS})
    step("POST /papers/{id}/answer-key blocked (400) when no answers",
         r.status_code == 400,
         f"HTTP {r.status_code}: {json.loads(r.data).get('error', '')[:60]}")

# ── 8. Answer key generated separately ───────────────────────────────────────
print("\n8. Generate answer key separately")
QUESTIONS_WITH_ANSWERS = [
    {**q, "answer": f"Sample answer for: {q['question'][:50]}"} for q in QUESTIONS_NO_ANSWERS
]

if paper_id:
    r = client.post(f"/api/papers/{paper_id}/answer-key", json={"questions": QUESTIONS_WITH_ANSWERS})
    d = json.loads(r.data)
    step("POST /papers/{id}/answer-key succeeds (200) with answers",
         r.status_code == 200,
         d.get("message", d.get("error", ""))[:60])
    step("Response includes answer_key encryption info",
         r.status_code == 200 and d.get("answer_key") is not None,
         str(d.get("answer_key")))

# ── 9. Original paper unchanged after answer key generation ───────────────────
print("\n9. Original paper unchanged after answer key generation")
if paper_id:
    r = client.get(f"/api/papers/{paper_id}")
    d = json.loads(r.data)
    step("Paper question_count unchanged after answer key generation",
         d.get("paper", {}).get("question_count") == len(QUESTIONS_NO_ANSWERS),
         f"count={d.get('paper', {}).get('question_count')}")

# ── 10. Answer key regeneration ───────────────────────────────────────────────
print("\n10. Answer key regeneration")
if paper_id:
    r = client.post(f"/api/papers/{paper_id}/answer-key", json={"questions": QUESTIONS_WITH_ANSWERS})
    d = json.loads(r.data)
    step("Answer key regeneration succeeds", r.status_code == 200,
         d.get("message", d.get("error", ""))[:60])
    r2 = client.get(f"/api/papers/{paper_id}")
    d2 = json.loads(r2.data)
    step("Paper still unchanged after answer key regeneration",
         d2.get("paper", {}).get("question_count") == len(QUESTIONS_NO_ANSWERS),
         f"count={d2.get('paper', {}).get('question_count')}")

# ── 11. Validation: bad pattern payload ───────────────────────────────────────
print("\n11. Pattern validation rejects bad data")
r = client.post("/api/pattern/custom", json={
    "name": "Bad Pattern",
    "total_marks": 100,
    "units": 5,
    "sections": [{"section": "A", "count": 2, "marks_each": 10, "total": 20}],  # total=20 ≠ 100
})
step("Pattern with wrong section totals rejected (400)", r.status_code == 400,
     json.loads(r.data).get("error", "")[:70])

r = client.post("/api/pattern/custom", json={
    "name": "Bad Sub-parts",
    "total_marks": 100,
    "units": 5,
    "sub_parts": [6, 6, 8],  # sum=20, 5*20=100 → should be OK
    "marks_per_question": 15,  # WRONG: 6+6+8=20 ≠ 15
    "sections": [{"section": f"Unit-{i}", "count": 2, "marks_each": 20, "total": 20} for i in range(1, 6)],
})
step("Pattern with sub_parts sum ≠ marks_per_question rejected (400)", r.status_code == 400,
     json.loads(r.data).get("error", "")[:70])

# Cleanup
if pat_id_for_paper:
    client.delete(f"/api/pattern/custom/{pat_id_for_paper}")

# ── Summary ───────────────────────────────────────────────────────────────────
print("\n" + "=" * 60)
passed = sum(1 for ok, _, _ in results if ok)
failed = sum(1 for ok, _, _ in results if not ok)
print(f"Results: {passed}/{len(results)} passed  |  {failed} failed")
if failed:
    print("\nFailed tests:")
    for ok, name, detail in results:
        if not ok:
            print(f"  ✗ {name}: {detail}")
print("=" * 60)
sys.exit(0 if failed == 0 else 1)
