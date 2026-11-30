"""Reading one item off a sheet: single mark, blank, or multiple.

This is the decision the whole scan hangs on. A response is a single mark, or
it is flagged - blank or multiple - and a flagged item scores zero until the
teacher resolves it against the paper. Getting it wrong in the lenient
direction silently scores a learner for a mark they did not make; getting it
wrong in the strict direction buries the teacher in flags.

Driven through `_classify` with fill ratios rather than through a photograph,
because what is being pinned is the rule, not the camera.
"""

from __future__ import annotations

import pytest

from api.scanning.infrastructure.omr_scanner import (
    AMBIGUITY_RATIO,
    FILL_THRESHOLD,
    GridBubbleDetector,
)

OPTIONS = ("A", "B", "C", "D", "E")


@pytest.fixture
def detector() -> GridBubbleDetector:
    return GridBubbleDetector()


def ratios(**shaded: float) -> dict[str, float]:
    """Fill ratios for the five bubbles; anything unnamed is clean paper."""
    base = dict.fromkeys(OPTIONS, 0.02)
    base.update(shaded)
    return base


# --------------------------------------------------------------------------- #
# A single mark                                                                #
# --------------------------------------------------------------------------- #
def test_one_firmly_shaded_bubble_reads_as_that_answer(detector):
    item = detector._classify(1, ratios(C=0.95))

    assert item.marked_option == "C"
    assert item.flag == "none"


@pytest.mark.parametrize("option", OPTIONS)
def test_every_option_can_be_read(detector, option):
    """Five bubbles per item, A to E, matching the printed sheets."""
    item = detector._classify(1, ratios(**{option: 0.9}))

    assert item.marked_option == option
    assert item.flag == "none"


def test_a_mark_just_over_the_threshold_counts(detector):
    item = detector._classify(1, ratios(B=FILL_THRESHOLD + 0.01))

    assert item.marked_option == "B"
    assert item.flag == "none"


def test_a_faint_smudge_beside_a_firm_mark_does_not_flag_it(detector):
    """A learner's eraser mark should not cost them the item."""
    item = detector._classify(1, ratios(D=0.95, A=0.05))

    assert item.marked_option == "D"
    assert item.flag == "none"


# --------------------------------------------------------------------------- #
# Blank                                                                        #
# --------------------------------------------------------------------------- #
def test_an_untouched_item_is_blank(detector):
    item = detector._classify(1, ratios())

    assert item.marked_option is None
    assert item.flag == "blank"


def test_a_mark_under_the_threshold_is_blank_rather_than_a_guess(detector):
    """Below the threshold there is no answer to score, so it is flagged."""
    item = detector._classify(1, ratios(A=FILL_THRESHOLD - 0.01))

    assert item.flag == "blank"
    assert item.marked_option is None


# --------------------------------------------------------------------------- #
# Multiple                                                                     #
# --------------------------------------------------------------------------- #
def test_two_equally_shaded_bubbles_are_a_multiple_mark(detector):
    item = detector._classify(1, ratios(C=0.9, D=0.9))

    assert item.flag == "multiple"


def test_a_multiple_records_which_bubbles_were_shaded(detector):
    """The teacher resolving it needs to know what was on the paper."""
    item = detector._classify(1, ratios(C=0.9, D=0.88))

    assert item.marked_option is not None
    assert set(item.marked_option) == {"C", "D"}


def test_a_second_mark_close_to_the_first_is_a_multiple(detector):
    """Close enough that nobody can say which the learner meant."""
    firm = 0.90
    item = detector._classify(1, ratios(A=firm, B=firm * AMBIGUITY_RATIO + 0.01))

    assert item.flag == "multiple"


def test_a_second_mark_clearly_lighter_than_the_first_is_not(detector):
    """One mark is plainly the answer and the other is a leftover."""
    firm = 0.90
    item = detector._classify(1, ratios(A=firm, B=firm * AMBIGUITY_RATIO - 0.2))

    assert item.flag == "none"
    assert item.marked_option == "A"


def test_three_shaded_bubbles_are_all_recorded(detector):
    item = detector._classify(1, ratios(A=0.9, B=0.9, C=0.9))

    assert item.flag == "multiple"
    assert set(item.marked_option) == {"A", "B", "C"}


def test_every_bubble_shaded_is_a_multiple_not_an_answer(detector):
    item = detector._classify(1, ratios(**dict.fromkeys(OPTIONS, 0.95)))

    assert item.flag == "multiple"


# --------------------------------------------------------------------------- #
# What comes back                                                              #
# --------------------------------------------------------------------------- #
def test_the_item_number_is_carried_through(detector):
    """A response read off the wrong row would score the wrong question."""
    item = detector._classify(37, ratios(B=0.9))

    assert item.item_no == 37


def test_the_fill_ratios_are_kept_for_review(detector):
    """So a flagged item can be shown with what was actually measured."""
    item = detector._classify(1, ratios(C=0.9, D=0.88))

    assert item.fill_ratios is not None
    assert set(item.fill_ratios) == set(OPTIONS)


@pytest.mark.parametrize(
    "shaded",
    [{}, {"A": 0.9}, {"A": 0.9, "B": 0.9}, dict.fromkeys(OPTIONS, 0.9)],
)
def test_the_flag_is_always_one_of_the_three_known_values(detector, shaded):
    item = detector._classify(1, ratios(**shaded))

    assert item.flag in ("none", "blank", "multiple")
