"""The Kaggle bridge imports the official client in a subprocess, so a broken install only shows up at run time.
kaggle 2.2.5 imports `six` without listing it; this catches that kind of break when the image is built."""

import pytest


def test_kaggle_client_imports() -> None:
    pytest.importorskip("kaggle")
    from kaggle.api.kaggle_api_extended import KaggleApi  # noqa: F401
