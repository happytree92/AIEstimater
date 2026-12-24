"""What `similar.py` keeps of the rows that it has read, so that memory stays small."""

from collections.abc import Callable

import pytest

from estimator.workspace import similar
from estimator.workspace.vehicle import Car, without

READERS = [similar._works, similar._part]


@pytest.fixture
def read(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The texts that were read, and not only looked up."""
    texts: list[str] = []

    def counting(text: str, car: Car) -> str:
        texts.append(text)
        return without(text, car)

    monkeypatch.setattr(similar, "without", counting)
    return texts


@pytest.mark.parametrize("reader", READERS)
def test_a_short_text_is_read_once(reader: Callable[[str, Car], object], read: list[str]) -> None:
    text = "kept once ".ljust(200, "x")
    assert reader(text, Car()) == reader(text, Car())
    assert read == [text]


@pytest.mark.parametrize("reader", READERS)
def test_a_long_text_is_not_kept(reader: Callable[[str, Car], object], read: list[str]) -> None:
    text = "never kept ".ljust(201, "x")
    assert reader(text, Car()) == reader(text, Car())
    assert read == [text, text]


@pytest.mark.parametrize("reader", READERS)
def test_only_so_many_are_kept(reader: Callable[[str, Car], object], read: list[str]) -> None:
    for n in range(4097):
        reader(f"number {n} of many", Car())
    reader("number 4096 of many", Car())
    assert len(read) == 4097
    reader("number 0 of many", Car())
    assert len(read) == 4098
