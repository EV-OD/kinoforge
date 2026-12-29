import os
import tempfile

os.environ["KINOFORGE_HOME"] = tempfile.mkdtemp(prefix="kf-home-")

os.environ["KINOFORGE_GPU"] = "CPU"  # compiling GPU kernels in every worker is slow; test_render_engines uses the GPU

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def eng():
    from kinoforge.core.engine import engine

    engine.start()
    return engine


@pytest.fixture
def kf(eng):
    from kinoforge.client import Local

    eng.reset()
    return Local(eng)


@pytest.fixture(scope="session")
def can_eevee(eng):
    """EEVEE needs a GPU or software GL; CI Linux may have neither."""
    return os.environ.get("KF_NO_EEVEE") != "1"
