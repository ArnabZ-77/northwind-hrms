"""Unit tests for the pure leave rules: every worked example in the plan,
plus the month-by-month and year-boundary rules (tests 1-6 of the plan)."""

from datetime import date

import pytest

from app.leave.rules import CASUAL, SICK, chargeable_days, credited, days_by_year, first_credit_month

LONG_SERVING = date(2019, 6, 10)
XMAS_2026 = {date(2026, 12, 25)}


# Worked examples -----------------------------------------------------------

def test_long_serving_employee_on_24_dec_2026_has_12_casual():
    assert credited(CASUAL, LONG_SERVING, 2026, date(2026, 12, 24)) == 12


def test_same_person_on_4_jan_2027_has_1_casual_and_8_sick():
    today = date(2027, 1, 4)
    assert credited(CASUAL, LONG_SERVING, 2027, today) == 1
    assert credited(SICK, LONG_SERVING, 2027, today) == 8


def test_joined_1_jul_2026_at_year_end():
    assert credited(CASUAL, date(2026, 7, 1), 2026, date(2026, 12, 31)) == 6
    assert credited(SICK, date(2026, 7, 1), 2026, date(2026, 12, 31)) == 4


def test_joined_20_aug_2026_at_year_end():
    assert credited(CASUAL, date(2026, 8, 20), 2026, date(2026, 12, 31)) == 4
    assert credited(SICK, date(2026, 8, 20), 2026, date(2026, 12, 31)) == 3


def test_joined_20_aug_2026_checked_25_aug():
    assert credited(CASUAL, date(2026, 8, 20), 2026, date(2026, 8, 25)) == 0
    assert credited(SICK, date(2026, 8, 20), 2026, date(2026, 8, 25)) == 3


def test_joined_16_dec_2026_gets_no_sick_leave_for_2026():
    assert credited(SICK, date(2026, 12, 16), 2026, date(2026, 12, 31)) == 0
    assert credited(CASUAL, date(2026, 12, 16), 2026, date(2026, 12, 31)) == 0


def test_holiday_weekend_thu_24_to_mon_28_dec_2026_charges_2_days():
    days = chargeable_days(date(2026, 12, 24), date(2026, 12, 28), XMAS_2026)
    assert days == [date(2026, 12, 24), date(2026, 12, 28)]


def test_weekend_only_request_has_no_working_days():
    assert chargeable_days(date(2026, 12, 26), date(2026, 12, 27), XMAS_2026) == []


def test_request_across_new_year_charges_each_year_separately():
    holidays = {date(2027, 1, 1)}
    days = chargeable_days(date(2026, 12, 30), date(2027, 1, 4), holidays)
    assert days_by_year(days) == {2026: 2, 2027: 1}


# Plan tests 3-6 ------------------------------------------------------------

def test_casual_credit_month_by_month():
    for month in range(1, 13):
        assert credited(CASUAL, LONG_SERVING, 2027, date(2027, month, 1)) == month
        assert credited(CASUAL, LONG_SERVING, 2027, date(2027, month, 28)) == month


def test_new_year_resets_casual_with_no_carry_forward():
    assert credited(CASUAL, LONG_SERVING, 2026, date(2026, 12, 31)) == 12
    assert credited(CASUAL, LONG_SERVING, 2027, date(2027, 1, 1)) == 1
    # The 2026 figure stays frozen at 12; nothing moves into 2027.
    assert credited(CASUAL, LONG_SERVING, 2026, date(2027, 6, 1)) == 12


def test_sick_credit_on_31_dec_and_1_jan():
    assert credited(SICK, LONG_SERVING, 2027, date(2026, 12, 31)) == 0
    assert credited(SICK, LONG_SERVING, 2027, date(2027, 1, 1)) == 8


def test_joiners_on_15th_and_16th_differ_by_one_month():
    year_end = date(2026, 12, 31)
    on_15 = date(2026, 3, 15)
    on_16 = date(2026, 3, 16)
    assert first_credit_month(on_15, 2026) == 3
    assert first_credit_month(on_16, 2026) == 4
    assert credited(CASUAL, on_15, 2026, year_end) == 10
    assert credited(CASUAL, on_16, 2026, year_end) == 9
    assert credited(SICK, on_15, 2026, year_end) == 7  # 8*10/12 = 6.67 -> 7
    assert credited(SICK, on_16, 2026, year_end) == 6  # 8*9/12 = 6


def test_nothing_credited_before_joining_or_for_future_years():
    assert credited(CASUAL, date(2026, 7, 1), 2026, date(2026, 6, 30)) == 0
    assert credited(SICK, date(2026, 7, 1), 2026, date(2026, 6, 30)) == 0
    assert credited(CASUAL, LONG_SERVING, 2027, date(2026, 12, 24)) == 0
    assert credited(SICK, LONG_SERVING, 2025, date(2026, 1, 1)) == 8


@pytest.mark.parametrize("month,expected", [(1, 8), (2, 7), (3, 7), (4, 6), (5, 5), (6, 5),
                                            (7, 4), (8, 3), (9, 3), (10, 2), (11, 1), (12, 1)])
def test_pro_rated_sick_for_each_joining_month(month, expected):
    joined = date(2026, month, 1)
    assert credited(SICK, joined, 2026, date(2026, 12, 31)) == expected


def test_supplied_2027_holiday_weekends():
    holidays_2027 = {date(2027, 1, 1), date(2027, 1, 26), date(2027, 3, 10), date(2027, 3, 22),
                     date(2027, 3, 26), date(2027, 5, 1), date(2027, 8, 15), date(2027, 10, 2),
                     date(2027, 10, 29), date(2027, 12, 25)}
    # Good Friday weekend: Thu 25 Mar to Mon 29 Mar 2027 -> Thursday and Monday.
    assert chargeable_days(date(2027, 3, 25), date(2027, 3, 29), holidays_2027) == [
        date(2027, 3, 25), date(2027, 3, 29)]
    # Holi on Monday 22 Mar: Fri 19 to Tue 23 -> Friday and Tuesday.
    assert len(chargeable_days(date(2027, 3, 19), date(2027, 3, 23), holidays_2027)) == 2
    # Independence Day falls on a Sunday: the week of 9-13 Aug is still 5 days.
    assert len(chargeable_days(date(2027, 8, 9), date(2027, 8, 16), holidays_2027)) == 6
