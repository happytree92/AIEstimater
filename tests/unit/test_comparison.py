from decimal import Decimal

from estimator.engine.comparison import delivered, historical_hours


def test_hours_use_one_observation_per_job_and_no_silent_rounding() -> None:
    assert historical_hours([[Decimal(1)]]) is None
    assert historical_hours([[Decimal(1)], []]) is None
    assert historical_hours([[Decimal(1)], [Decimal("1.0001")]]) is None
    result = historical_hours([[Decimal(2), Decimal(4)], [Decimal(9)]])
    assert result is not None
    assert result.observations == [Decimal(6), Decimal(9)]
    assert result.hours == Decimal("7.5")
    assert delivered(Decimal(1), None) is None
    assert delivered(Decimal(1), Decimal(0)) == "1.00"
