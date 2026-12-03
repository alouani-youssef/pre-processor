from pathlib import Path
from sklearn.model_selection import GroupKFold
from app.classification.model import TextClassifier
from app.datasets.jobs import JobCase, near_duplicate_groups
from app.documents import load_document_dataset
from app.evaluation.jobs_baseline import _segment_inputs, _document_text, pick_threshold
tr = load_document_dataset(Path("uses_cases/job_description/en/train.yaml"))
groups = near_duplicate_groups([JobCase(e.id, e.title, e.text, {}) for e in tr.examples])
texts=[t for e in tr.examples for t in _segment_inputs(e)]; labels=[s.label for e in tr.examples for s in e.segments]
grp=[g for e, g in zip(tr.examples, groups) for _ in e.segments]
grid=[round(0.2+0.05*i,2) for i in range(16)]+[0.97,0.99]
probs=[];correct=[]
for tri,tei in GroupKFold(5).split(texts,labels,grp):
    c=TextClassifier().fit([texts[i] for i in tri],[labels[i] for i in tri])
    for i in tei:
        top,p=c.predict_proba(texts[i])[0]; probs.append(p); correct.append(top==labels[i])
th=pick_threshold(probs,correct,0.9,grid); print('tfidf segments oof-acc',round(sum(correct)/len(correct),3),'th',th,'cov',round(sum(p>=th for p in probs)/len(probs),3))
