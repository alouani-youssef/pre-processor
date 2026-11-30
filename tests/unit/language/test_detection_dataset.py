from pathlib import Path

import yaml

from app.language.detection import FastTextDetector


def test_dataset_detection_rate() -> None:
    detector = FastTextDetector(Path("models/lid.176.ftz"))
    total = right = wrong = 0
    for lang in ("en", "fr"):
        for split in ("train", "eval"):
            path = Path(f"use_cases/{lang}/reservation_management_{split}.yaml")
            for example in yaml.safe_load(path.read_text())["dataset"]["examples"]:
                d = detector.detect(example["text"])
                total += 1
                if d.status == "detected":
                    right += d.language == lang
                    wrong += d.language != lang
    assert right / total >= 0.99, (right, total)
    assert wrong / total <= 0.005, (wrong, total)
