"""Proficiency bands - the single source of truth for every report.

These decide what the EQWART workbook prints in columns Z and AA, what the
coordinator sees ranked as least-mastered, and which learners are counted as
"75% and above". They were the one part of the system with no test at all,
which is the worst place for a silent off-by-one: a boundary that moves by a
point reclassifies a whole section and nothing anywhere says so.

The figures come from `docs/REQUIREMENTS.md` section 7, which is transcribed
from the DepEd template's own legend.
"""

from __future__ import annotations

import pytest

from api.reporting.domain.mastery import (
    instructional_assistance,
    mastery_level,
    proficient_cut_score,
    score_band,
    score_band_bounds,
)
from api.reporting.domain.model import InstructionalAssistance, MasteryLevel


# --------------------------------------------------------------------------- #
# An item's percent correct (EQWART column Z)                                  #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "percent, expected",
    [
        (0.0, MasteryLevel.not_proficient),
        (24.0, MasteryLevel.not_proficient),
        (24.01, MasteryLevel.low_proficient),
        (49.0, MasteryLevel.low_proficient),
        (49.01, MasteryLevel.nearly_proficient),
        (74.0, MasteryLevel.nearly_proficient),
        (74.01, MasteryLevel.proficient),
        (89.0, MasteryLevel.proficient),
        (89.01, MasteryLevel.highly_proficient),
        (100.0, MasteryLevel.highly_proficient),
    ],
)
def test_the_band_boundaries_are_where_the_legend_puts_them(percent, expected):
    """Each ceiling is inclusive: 24 is Not Proficient, 24.01 is not."""
    assert mastery_level(percent) is expected


def test_every_band_is_reachable():
    """A band nothing can land in would be a column nobody ever sees filled."""
    reached = {mastery_level(percent) for percent in range(0, 101)}

    assert reached == set(MasteryLevel)


def test_the_bands_never_go_backwards():
    """Monotonic: a higher percent is never a weaker band."""
    order = list(MasteryLevel)
    seen = [order.index(mastery_level(float(percent))) for percent in range(0, 101)]

    assert seen == sorted(seen)


# --------------------------------------------------------------------------- #
# The assistance paired with each band (EQWART column AA)                      #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "level, expected",
    [
        (MasteryLevel.not_proficient, InstructionalAssistance.reteach),
        (MasteryLevel.low_proficient, InstructionalAssistance.remediation),
        (MasteryLevel.nearly_proficient, InstructionalAssistance.intervention),
        (MasteryLevel.proficient, InstructionalAssistance.enhancement),
        (MasteryLevel.highly_proficient, InstructionalAssistance.advancement),
    ],
)
def test_each_band_carries_its_own_assistance(level, expected):
    assert instructional_assistance(level) is expected


def test_no_two_bands_share_an_assistance():
    """Otherwise the column could not be read back to a band."""
    assistance = [instructional_assistance(level) for level in MasteryLevel]

    assert len(set(assistance)) == len(assistance)


# --------------------------------------------------------------------------- #
# A learner's raw score (EQWART rows 194-198)                                  #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "score, expected",
    [
        (0, MasteryLevel.not_proficient),
        (15, MasteryLevel.not_proficient),
        (16, MasteryLevel.low_proficient),
        (30, MasteryLevel.low_proficient),
        (31, MasteryLevel.nearly_proficient),
        (45, MasteryLevel.nearly_proficient),
        (46, MasteryLevel.proficient),
        (54, MasteryLevel.proficient),
        (55, MasteryLevel.highly_proficient),
        (60, MasteryLevel.highly_proficient),
    ],
)
def test_a_sixty_item_score_lands_where_the_template_says(score, expected):
    """0-15, 16-30, 31-45, 46-54, 55-60 - the legend, exactly."""
    assert score_band(score, 60) is expected


@pytest.mark.parametrize(
    "score, expected",
    [
        (0, MasteryLevel.not_proficient),
        (7, MasteryLevel.not_proficient),
        (8, MasteryLevel.low_proficient),
        (15, MasteryLevel.low_proficient),
        (16, MasteryLevel.nearly_proficient),
        (22, MasteryLevel.nearly_proficient),
        (23, MasteryLevel.proficient),
        (27, MasteryLevel.proficient),
        (28, MasteryLevel.highly_proficient),
        (30, MasteryLevel.highly_proficient),
    ],
)
def test_a_thirty_item_score_lands_where_the_template_says(score, expected):
    """The summative tests are 30 items, so this is not a rounding footnote."""
    assert score_band(score, 30) is expected


def test_the_bounds_tile_the_whole_range_without_a_gap():
    """Every possible score belongs to exactly one band."""
    bounds = score_band_bounds(60)
    covered = set()
    for low, high in bounds.values():
        covered |= set(range(low, high + 1))

    assert covered == set(range(0, 61))


def test_the_bounds_do_not_overlap():
    bounds = score_band_bounds(60)
    spans = sorted(bounds.values())

    for (_, end), (start, _) in zip(spans, spans[1:]):
        assert start == end + 1


# --------------------------------------------------------------------------- #
# "Got 75% and above"                                                          #
# --------------------------------------------------------------------------- #
def test_the_proficient_cut_is_forty_six_of_sixty():
    """Mirrors the template's COUNTIFS(...,">="&$B$213)."""
    assert proficient_cut_score(60) == 46


def test_the_cut_is_the_bottom_of_the_proficient_band():
    """So the figure and the band can never disagree."""
    for item_count in (30, 60):
        cut = proficient_cut_score(item_count)
        assert score_band(cut, item_count) is MasteryLevel.proficient
        assert score_band(cut - 1, item_count) is MasteryLevel.nearly_proficient


def test_an_item_count_of_zero_does_not_divide_by_zero():
    """An assessment with no items is nonsense, but it must not crash a report."""
    assert score_band(0, 0) in set(MasteryLevel)
