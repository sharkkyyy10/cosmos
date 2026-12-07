from cosmos.rng import rng


def test_streams_are_reproducible_and_independent():
    assert rng(1, "a").random() == rng(1, "a").random()
    assert rng(1, "a").random() != rng(1, "b").random()
    assert rng(1).random() != rng(2).random()
