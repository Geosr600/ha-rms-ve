from pathlib import Path

import custom_components
import pytest

# Le module de test HA fournit son propre paquet custom_components : on y ajoute le nôtre.
custom_components.__path__ = [
    str(Path(__file__).parent.parent / "custom_components"),
    *custom_components.__path__,
]


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield
