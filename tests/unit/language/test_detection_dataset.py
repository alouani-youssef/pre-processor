from pathlib import Path

import yaml

from app.language.detection import FastTextDetector

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_dataset_detection_rate(fasttext_model_path: Path) -> None:
    detector = FastTextDetector(fasttext_model_path)
    total = right = wrong = 0
    misses: list[str] = []
    for lang in ("en", "fr"):
        for split in ("train", "eval"):
            path = REPO_ROOT / Path(f"uses_cases/reservation_management/{lang}/reservation_management_{split}.yaml")
            for example in yaml.safe_load(path.read_text())["dataset"]["examples"]:
                d = detector.detect(example["text"])
                total += 1
                if d.status == "detected" and d.language == lang:
                    right += 1
                    continue
                wrong += d.status == "detected"
                misses.append(f"{lang} {d.status}/{d.language}: {example['text'][:60]}")
    assert right / total >= 0.99, (right, total, misses)
    assert wrong / total <= 0.005, (wrong, total, misses)
