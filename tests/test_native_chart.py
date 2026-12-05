"""Offline smoke tests for the optional compiled PyO3 module."""

import pytest

native = pytest.importorskip("us_options_fetch")


@pytest.mark.parametrize(
    ("symbols", "ranges", "kwargs"),
    [
        ([], ["1d"], {}),
        (["SPY"], [], {}),
        ([" "], ["1d"], {}),
        (["SPY"], [" "], {}),
        (["SPY"], ["1d"], {"max_concurrency": 0}),
        (["SPY"], ["1d"], {"timeout": float("nan")}),
    ],
)
def test_native_batch_rejects_invalid_inputs(symbols, ranges, kwargs):
    if not hasattr(native, "fetch_chart_batch"):
        pytest.skip("older native extension")
    with pytest.raises(ValueError):
        native.fetch_chart_batch(symbols, ranges, **kwargs)
