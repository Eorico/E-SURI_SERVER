"""Item analysis - the arithmetic the whole report is built on.

Percent correct, the ranking that picks the five least-mastered competencies,
the discrimination index, and the statistics block. These feed EQWART columns
W to AA and rows 76 to 79, so an error here is an error on a form that goes to
the division office.

The reference is `docs/REQUIREMENTS.md` section 6, which is transcribed from
the workbook's own formulas.
"""

from __future__ import annotations

import statistics as _stats

import pytest

from api.reporting.domain.model import MasteryLevel
from api.reporting.domain.statistics import (
    discrimination_index,
    mean_percentage_score,
    percent,
    rank_descending,
    sample_stdev,
    summarise_scores,
)


# --------------------------------------------------------------------------- #
# Percent correct (EQWART column X)                                            #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "part, whole, expected",
    [(0, 30, 0.0), (15, 30, 50.0), (30, 30, 100.0), (1, 3, 33.33), (2, 3, 66.67)],
)
def test_percent_rounds_to_two_places_like_the_template(part, whole, expected):
    assert percent(part, whole) == expected


def test_percent_of_nothing_is_zero_rather_than_an_error():
    """The template guards this with IFERROR; a crash would blank a whole row."""
    assert percent(5, 0) == 0.0


def test_the_mean_percentage_score_is_the_mean_over_the_items():
    """MPS, EQWART rows 79 and 202."""
    assert mean_percentage_score(45.0, 60) == 75.0


# --------------------------------------------------------------------------- #
# Ranking (EQWART column Y)                                                    #
# --------------------------------------------------------------------------- #
def test_the_strongest_item_ranks_first():
    assert rank_descending([90.0, 50.0, 10.0]) == [1, 2, 3]


def test_the_weakest_item_carries_the_largest_rank():
    """Which is how the coordinator's five least-mastered are picked."""
    percents = [80.0, 20.0, 55.0, 95.0]

    ranks = rank_descending(percents)

    weakest = percents.index(min(percents))
    assert ranks[weakest] == max(ranks)


def test_a_tie_shares_a_rank_the_way_excel_does():
    """RANK(...,0): two values tied at second are both 2, and 3 is skipped."""
    assert rank_descending([90.0, 50.0, 50.0, 10.0]) == [1, 2, 2, 4]


def test_ranking_nothing_returns_nothing():
    assert rank_descending([]) == []


def test_every_item_gets_a_rank():
    percents = [float(value) for value in range(0, 60)]

    assert len(rank_descending(percents)) == len(percents)


# --------------------------------------------------------------------------- #
# Discrimination index                                                         #
# --------------------------------------------------------------------------- #
def test_an_item_only_the_strong_papers_got_right_discriminates_fully():
    """Every upper-group paper correct, every lower-group paper wrong."""
    papers = [(score, score >= 50) for score in range(0, 100)]

    assert discrimination_index(papers) == 1.0


def test_an_item_only_the_weak_papers_got_right_discriminates_negatively():
    """A negative index is the signal that an item is miskeyed."""
    papers = [(score, score < 50) for score in range(0, 100)]

    assert discrimination_index(papers) == -1.0


def test_an_item_everyone_got_right_does_not_discriminate():
    papers = [(score, True) for score in range(0, 100)]

    assert discrimination_index(papers) == 0.0


def test_an_item_nobody_got_right_does_not_discriminate():
    papers = [(score, False) for score in range(0, 100)]

    assert discrimination_index(papers) == 0.0


def test_too_few_papers_to_split_returns_zero_rather_than_a_number():
    """A 27% group of one paper is not a group; inventing an index misleads."""
    assert discrimination_index([(30, True)]) == 0.0
    assert discrimination_index([]) == 0.0


def test_the_groups_are_the_upper_and_lower_twenty_seven_percent():
    """100 papers -> 27 in each group, so one correct paper moves it by 1/27."""
    papers = [(score, False) for score in range(0, 100)]
    # Make the single strongest paper correct.
    papers[-1] = (99, True)

    assert discrimination_index(papers) == round(1 / 27, 3)


# --------------------------------------------------------------------------- #
# The statistics block                                                         #
# --------------------------------------------------------------------------- #
def test_an_assessment_nobody_sat_reports_zeroes_rather_than_crashing():
    summary = summarise_scores([], item_count=60)

    assert summary.paper_count == 0
    assert summary.mean == 0.0
    assert summary.possible_points == 60


def test_the_block_reports_what_the_panel_shows():
    scores = [10, 20, 30, 40, 50]

    summary = summarise_scores(scores, item_count=60)

    assert summary.paper_count == 5
    assert summary.minimum == 10
    assert summary.maximum == 50
    assert summary.total == 150
    assert summary.mean == 30.0
    assert summary.median == 30.0


def test_the_standard_deviation_matches_excels_stdev():
    """Sample, not population - the template uses STDEV."""
    scores = [12, 45, 33, 28, 51]

    assert summarise_scores(scores, 60).stdev == pytest.approx(
        _stats.stdev([float(s) for s in scores]), abs=0.01
    )


def test_one_paper_has_no_standard_deviation():
    """A sample of one has no spread; Excel returns an error, we return zero."""
    assert sample_stdev([42.0]) == 0.0
    assert summarise_scores([42], 60).stdev == 0.0


def test_every_figure_is_also_offered_as_a_percent():
    """Table 2 prints both; computing the percent twice is how they drift."""
    summary = summarise_scores([30, 45, 60], item_count=60)

    assert summary.minimum_percent == 50.0
    assert summary.maximum_percent == 100.0
    assert summary.mean_percent == percent(summary.mean, 60)


def test_learners_are_split_at_the_proficient_cut():
    """46 of 60 is the cut, so 45 is below it and 46 is not."""
    summary = summarise_scores([45, 46], item_count=60)

    assert summary.at_or_above_75 == 1
    assert summary.below_75 == 1


def test_the_two_sides_of_the_cut_account_for_every_paper():
    scores = [0, 15, 16, 30, 31, 45, 46, 54, 55, 60]

    summary = summarise_scores(scores, item_count=60)

    assert summary.at_or_above_75 + summary.below_75 == len(scores)


def test_every_paper_is_counted_in_exactly_one_band():
    scores = [0, 15, 16, 30, 31, 45, 46, 54, 55, 60]

    summary = summarise_scores(scores, item_count=60)

    assert sum(summary.band_counts.values()) == len(scores)
    assert set(summary.band_counts) <= set(MasteryLevel)
