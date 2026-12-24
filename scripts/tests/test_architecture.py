import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TEMPLATE_ROOT = Path(__file__).resolve().parents[2] / 'template'


@pytest.fixture
def versioned_router(tmp_path: Path) -> Path:
    shutil.copyfile(TEMPLATE_ROOT / 'pyproject.toml', tmp_path / 'pyproject.toml')
    shutil.copytree(TEMPLATE_ROOT / 'app', tmp_path / 'app', ignore=shutil.ignore_patterns('tests', '__pycache__'))
    version = tmp_path / 'app' / 'api' / 'v2'
    routers = version / 'routers'
    routers.mkdir(parents=True)
    (version / '__init__.py').touch()
    (routers / '__init__.py').touch()
    shutil.copyfile(tmp_path / 'app' / 'api' / 'v1' / 'deps.py', version / 'deps.py')
    return routers / 'items.py'


@pytest.mark.parametrize(
    ('router_import', 'expected_exit'),
    [
        ('from app.api.v2.deps import get_item_service', 0),
        ('from app.repositories.items import ItemRepository', 1),
    ],
    ids=['allows-dependency-provider', 'rejects-direct-persistence'],
)
def test_router_architecture(tmp_path: Path, versioned_router: Path, router_import: str, expected_exit: int) -> None:
    versioned_router.write_text(f'{router_import}\n', encoding='utf-8')
    executable = 'lint-imports.exe' if sys.platform == 'win32' else 'lint-imports'
    result = subprocess.run(
        [str(Path(sys.executable).with_name(executable)), '--no-cache'],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    assert result.returncode == expected_exit, result.stdout + result.stderr
    if expected_exit == 1:
        assert 'app.api.v2.routers.items -> app.repositories.items' in result.stdout
