from pathlib import Path
import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from app.classification.encoder import DEFAULT_ENCODER_DIR, CachedEncoder, SentenceEncoder
from app.classification.model import _pipeline, prepare
from app.datasets.jobs import JobCase, near_duplicate_groups
from app.documents import load_document_dataset
from app.evaluation.jobs_baseline import _segment_inputs, _document_text, pick_threshold
tr = load_document_dataset(Path("uses_cases/job_description/en/train.yaml"))
groups = near_duplicate_groups([JobCase(e.id, e.title, e.text, {}) for e in tr.examples])
enc = CachedEncoder(SentenceEncoder(DEFAULT_ENCODER_DIR))
grid=[round(0.2+0.05*i,2) for i in range(16)]+[0.97,0.99]
tasks={"segments":([t for e in tr.examples for t in _segment_inputs(e)],[s.label for e in tr.examples for s in e.segments],[g for e,g in zip(tr.examples,groups) for _ in e.segments])}
for n in ("role_kind","seniority"):
    tasks[n]=([_document_text(e) for e in tr.examples],[e.labels[n] for e in tr.examples],groups)
for task,(texts,labels,grp) in tasks.items():
    E=enc.encode(texts)
    for w in (0.5,1.0,2.0):
        for C in (10,):
            probs=[];correct=[]
            for tri,tei in GroupKFold(5).split(texts,labels,grp):
                ytr=[labels[i] for i in tri]
                if len(set(ytr))<2: continue
                feats=_pipeline().named_steps["features"]
                Xtr=feats.fit_transform([prepare(texts[i]) for i in tri]); Xte=feats.transform([prepare(texts[i]) for i in tei])
                Xtr=hstack([Xtr,csr_matrix(E[tri]*w)]).tocsr(); Xte=hstack([Xte,csr_matrix(E[tei]*w)]).tocsr()
                h=LogisticRegression(C=C,class_weight="balanced",max_iter=3000,random_state=0).fit(Xtr,ytr)
                for row,i in zip(h.predict_proba(Xte),tei):
                    k=row.argmax(); probs.append(row[k]); correct.append(h.classes_[k]==labels[i])
            th=pick_threshold(probs,correct,0.9,grid)
            cov=sum(p>=th for p in probs)/len(probs) if th else 0
            print(f"{task:<10} hybrid w={w} C={C} oof-acc={sum(correct)/len(correct):.3f} th={th} cov@0.90={cov:.3f}")
