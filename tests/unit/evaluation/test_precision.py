from app.classification.model import TextClassifier
from app.evaluation.precision import CalibratedClassifier, cv_threshold, pick_threshold

WORDS = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november "
    "oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu amber basil "
    "cedar dune ember fjord grove heath iris jade kelp lotus maple nectar opal pine quartz "
    "reef sage thyme umber vine willow yarrow zinnia"
).split()


def distinct_words(i: int, n: int) -> str:
    """`n` words that differ enough between two values of `i` to never look alike."""
    return " ".join(WORDS[(i * 7 + k * (i + 3)) % len(WORDS)] + str(i) for k in range(n))


def test_pick_threshold_lowest_meeting_target() -> None:
    assert pick_threshold([0.9, 0.8, 0.6, 0.4], [True, True, False, True], 1.0) == 0.65


def test_pick_threshold_none_when_unreachable() -> None:
    assert pick_threshold([0.9, 0.8], [False, False], 0.9) is None


def test_cv_threshold_groups_keep_duplicates_together() -> None:
    texts, labels, groups = [], [], []
    for i in range(20):
        for _ in range(2):  # every text appears twice, in the same group
            texts.append(distinct_words(i, 6))
            labels.append("a" if i % 2 else "b")
            groups.append(i)
    leaky = cv_threshold(texts, labels, target=1.0)
    grouped = cv_threshold(texts, labels, target=1.0, groups=groups)
    assert leaky is not None  # copies in the training fold make every text look easy
    assert grouped is None or grouped > leaky


def test_cv_threshold_uses_factory() -> None:
    calls = []

    def factory() -> TextClassifier:
        calls.append(1)
        return TextClassifier()

    texts = [distinct_words(i, 5) for i in range(10)]
    labels = ["a" if i % 2 else "b" for i in range(10)]
    cv_threshold(texts, labels, 0.9, folds=5, factory=factory)
    assert len(calls) == 5


def test_calibrated_abstains_with_one_label() -> None:
    clf = CalibratedClassifier(["x y", "z w"], ["a", "a"], 0.9)
    assert clf.threshold is None and clf.predict("x y") is None


class _AlwaysTop:
    """Predicts `top` with 0.95, except texts containing "x", predicted `other` with 0.95."""

    def __init__(self, top: str, other: str) -> None:
        self.top, self.other = top, other

    def fit(self, texts: list[str], labels: list[str]) -> "_AlwaysTop":
        return self

    def predict_proba(self, text: str) -> list[tuple[str, float]]:
        return [(self.other if "x" in text else self.top, 0.95)]


def test_cv_threshold_ignores_the_ignored_value() -> None:
    # 36 correct "none" predictions hide 2 wrong stated ones (36/40 = 90% overall).
    texts = ["a"] * 38 + ["x"] * 2
    labels = ["none"] * 36 + ["stated"] * 2 + ["none"] * 2
    factory = lambda: _AlwaysTop("none", "stated")  # noqa: E731
    assert cv_threshold(texts, labels, 0.9, factory=factory) is not None
    assert cv_threshold(texts, labels, 0.9, factory=factory, ignore="none") is None
