"""Tests for the region check of POST /download in app.py."""

import pytest

import app

NAN = float("nan")
INFINITY = float("inf")


@pytest.mark.parametrize("region, problem", [
    ([3797132.0, 3137432.0, 3965925.0, 3291676.0], ""),
    ([NAN, 3137432.0, 3965925.0, 3291676.0], "finite"),
    ([3797132.0, 3137432.0, INFINITY, 3291676.0], "finite"),
    ([3965925.0, 3137432.0, 3797132.0, 3291676.0], "min smaller than its max"),
    ([1.0, 2.0, 3.0], "4 numbers"),
])
def test_region_problem(region, problem):
    found = app.region_problem(region)
    if problem == "":
        assert found == ""
    else:
        assert problem in found
