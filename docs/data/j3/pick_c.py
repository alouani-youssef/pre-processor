"""Train-only: coverage at 0.90 precision under grouped CV, for several head C values."""
import sys
from pathlib import Path
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from app.classification.encoder import DEFAULT_ENCODER_DIR, CachedEncoder, SentenceEncoder
from app.datasets.jobs import JobCase, near_duplicate_groups
from app.documents import load_document_dataset
from app.evaluation.jobs_baseline import _segment_inputs, _document_text, pick_threshold

tr = load_document_dataset(Path("uses_cases/job_description/en/train.yaml"))
groups = near_duplicate_groups([JobCase(e.id, e.title, e.text, {}) for e in tr.examples])
enc = CachedEncoder(SentenceEncoder(DEFAULT_ENCODER_DIR))
tasks = {
    "segments": ([t for e in tr.examples for t in _segment_inputs(e)],
                 [s.label for e in tr.examples for s in e.segments],
                 [g for e, g in zip(tr.examples, groups) for _ in e.segments]),
}
for name in ("role_kind", "seniority"):
    tasks[name] = ([_document_text(e) for e in tr.examples], [e.labels[name] for e in tr.examples], groups)
for task, (texts, labels, grp) in tasks.items():
    X = enc.encode(texts)
    for C in (1, 10, 100, 1000):
        probs, correct = [], []
        for tri, tei in GroupKFold(n_splits=5).split(X, labels, grp):
            ytr = [labels[i] for i in tri]
            if len(set(ytr)) < 2:
                continue
            head = LogisticRegression(C=C, class_weight="balanced", max_iter=5000, random_state=0).fit(X[tri], ytr)
            P = head.predict_proba(X[tei])
            for row, i in zip(P, tei):
                k = row.argmax(); probs.append(row[k]); correct.append(head.classes_[k] == labels[i])
        th = pick_threshold(probs, correct, 0.90)
        cov = sum(p >= th for p in probs) / len(probs) if th else 0.0
        acc = sum(correct) / len(correct)
        print(f"{task:<10} C={C:<5} oof-acc={acc:.3f} threshold={th} coverage@0.90={cov:.3f}")
