"""Language identification: FastText with masking and relative EN/FR confidence."""

from .fasttext_detector import FastTextDetector, mask_for_detection

__all__ = ["FastTextDetector", "mask_for_detection"]
