"""Запуск исходных features/*.feature с шагами и окружением из tests/."""
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main():
    try:
        from behave.__main__ import run_behave
        from behave.configuration import Configuration
    except ModuleNotFoundError as error:
        if error.name != "behave":
            raise
        print("Установите зависимости тестов из tests/requirements.txt.")
        return 2

    # Пути в аргументах и пути из .feature считаются от корня проекта.
    os.chdir(ROOT)
    config = Configuration(sys.argv[1:])
    config.paths = config.paths or [str(ROOT / "features")]
    config.steps_dir = str(ROOT / "tests" / "steps")
    config.environment_file = str(ROOT / "tests" / "environment.py")
    return run_behave(config)


if __name__ == "__main__":
    raise SystemExit(main())
