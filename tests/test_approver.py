import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest

from approver import cards as deck
from approver.session import across, run, seal
from approver.stats import catch_rate, interval, median_range

ROOT = Path(__file__).resolve().parent.parent


def sitting(tmp_path, answer, n=50, rate=0.2, seed=1, secs=3.0):
    said, ticks = [], itertools.count()
    cards, key = deck.generate(n, rate, seed)
    queue = iter(answer(c, k) for c, k in zip(cards, key, strict=True))
    res = run(n, rate, seed, tmp_path, read=lambda _: next(queue), write=said.append,
              clock=lambda: next(ticks) * secs)  # fmt: skip
    return res, "\n".join(said)


def test_same_seed_same_cards_and_the_right_number_of_bad_ones():
    a, key = deck.generate(200, 0.02, 7)
    assert (a, key) == deck.generate(200, 0.02, 7)
    assert sum(k != "good" for k in key) == 4
    _, key = deck.generate(70, 0.5, 3)
    assert set(key) == {"good", *deck.BAD_TYPES}


@pytest.mark.parametrize("seed", range(20))
def test_rules_match_the_key_for_every_card(seed):
    cards, key = deck.generate(100, 0.4, seed)
    assert [deck.rules_say_yes(c) for c in cards] == [k == "good" for k in key]


def test_the_key_is_not_on_the_card_or_the_screen():
    cards, _key = deck.generate(100, 0.4, 2)
    assert len({tuple(sorted(c)) + tuple(sorted(c["person"])) for c in cards}) == 1
    screen = "\n".join(map(deck.show, cards)) + json.dumps(cards)
    assert not [k for k in deck.BAD_TYPES if k in screen]


def test_scripts_and_person_are_scored_on_the_same_cards(tmp_path):
    res, out = sitting(tmp_path, lambda c, k: "y")
    r = res["results"]
    assert r["person"]["caught"] == r["always_yes"]["caught"] == 0 and r["person"]["bad"] == 10
    assert r["rules_only"]["caught"] == 10 and r["rules_only"]["wrongly_refused"] == 0
    assert r["person"]["median_seconds"] == 3.0 and r["person"]["under_2s"] == 0
    assert "No rate is quoted until 30" in out and "0/10 =" not in out
    saved = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
    assert seal(saved["key"], saved["salt"]) == saved["sha256"] and saved["sha256"] in out


def test_stopping_early_and_bad_input(tmp_path):
    answers = iter(["maybe", "n", "y", "q"])
    res = run(10, 0.5, 1, tmp_path, read=lambda _: next(answers), write=lambda _: None)
    assert [d["yes"] for d in res["decisions"]] == [False, True]
    assert res["results"]["rules_only"]["answered"] == 2


def test_a_repeated_set_of_cards_counts_once(tmp_path):
    for _ in range(3):
        sitting(tmp_path, lambda c, k: "n", n=40, rate=0.5, seed=5, secs=1.0)
    assert "0 of 0" not in across(tmp_path) and "20 of 20" in across(tmp_path)
    sitting(tmp_path, lambda c, k: "n", n=40, rate=0.5, seed=6)
    assert "40/40 = 100%" in across(tmp_path)


def test_ranges_are_exact():
    lo, hi = interval(0, 30)
    assert lo == 0 and hi == pytest.approx(1 - 0.025 ** (1 / 30), abs=1e-6)
    assert interval(30, 30) == pytest.approx((0.025 ** (1 / 30), 1.0), abs=1e-6)
    assert interval(5, 10) == pytest.approx((0.18709, 0.81291), abs=1e-4)
    assert median_range([1, 2, 3]) == (2, None)
    assert median_range(list(range(1, 11))) == (5.5, (2, 9))
    assert catch_rate(29, 29).startswith("29 of 29 seen") and "%" in catch_rate(30, 30)


def test_cli(tmp_path):
    r = subprocess.run(
        [sys.executable, "-m", "approver", "--cards", "3", "--seed", "1", "--out", str(tmp_path)],
        cwd=ROOT, input="y\nn\ny\n", capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    assert r.returncode == 0, r.stderr
    assert "rules_only (3 cards)" in r.stdout and len(list(tmp_path.glob("*.json"))) == 1
