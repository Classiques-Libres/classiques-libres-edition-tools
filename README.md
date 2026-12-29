<div align="center">
<img src="src/clet/data/templates/logo.svg" role="img" width="200" alt="Classiques Libres Logo"/>
<br>

[![license][badge-license]][link-license] [![OS][badge-platforms]][link-website]
<br>
[![python][badge-python]][link-python] [![uv][badge-uv]][link-uv] [![ruff][badge-ruff]][link-ruff] [![ruff][badge-ty]][link-ty]
<br>
[![pytest][badge-pytest]][link-pytest] [![pytest-cov][badge-coverage]][link-coverage] [![pyscn][badge-pyscn]][link-pyscn] [![bandit][badge-bandit]][link-bandit]

</div>

# Classiques Libres Edition Tools (CLET)

A collection of tools Classiques Libres uses to produce its ebooks, including basic setup of ebooks, text processing, and build tools.

## Using toolset

The project is built and run with UV.

To run:
```bash
uv run clet -h
```

The edition process generally includes the following steps, in order:

1. create-draft
2. split-file
3. clean
4. typogrify
5. interactive-replace
6. find-unusual-characters
7. semanticate
8. build-title
9. build-manifest
10. build-spine
11. build-toc
12. lint
13. build

## Extending importers and typography

An importer in `src/clet/lib/importers/*_importer.py` registers its identifier,
URL matcher, import function, and a capabilities function with `register_importer`
from `importer_registry`. The capabilities function receives the normalized URL
and declares whether the importer can supply the author and title, as well as
any source-specific default license and warnings. Missing metadata is checked
again after import. A module
in `src/clet/lib/typography/` registers its language and text transformation
with `register_typography` from `typography_registry`. Both registries discover
their modules automatically and reject duplicate identifiers.

## Running tests and code checks

To format and lint:
```bash
uv run ruff format      # Format code
uv run ruff check       # Lint check
```

To type-check:
```bash
uv run ty check         # Type check with ty
uv run pyright          # Type check with pyright
```

To run the tests:
```bash
uv run pytest           # Run Python tests
uv run pytest -n auto   # Run multithreaded Python tests
```

To run coverage report:
```bash
uv run pytest --cov=clet  # Generate Coverage report
uv run coverage report    # Generate Coverage report
uv run coverage html      # Generate HTML Coverage report
```

To run other scanners (Bandit, pyscn)
```bash
uvx bandit -c pyproject.toml -r src  # Run bandit security scan
uvx pyscn@latest analyze .           # Run pyscn code quality analyser
```

To build and run locally
```bash
uv build                               # Build distribution files
uvx dist/clet-0.1.0-py3-none-any.whl   # Run the distribution
```

To update dependencies in `uv.lock` without rewriting version bounds in `pyproject.toml`.
```bash
uv sync --upgrade                  # Upgrade all dependencies
uv lock --upgrade-package <pkg>    # Upgrade individual package
```

[badge-license]: https://img.shields.io/github/license/Classiques-Libres/edition-tools?color=blue
[badge-platforms]: https://img.shields.io/badge/platforms-macOS%2C%20Windows%2C%20Linux-green
[badge-python]: https://img.shields.io/python/required-version-toml?tomlFilePath=https%3A%2F%2Fraw.githubusercontent.com%2FClassiques-Libres%2Fclassiques-libres-edition-tools%2Fmain%2Fpyproject.toml&logo=python&logoColor=ffdd54
[badge-uv]: https://img.shields.io/badge/built%20with-uv-green
[badge-ruff]: https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json  
[badge-ty]: https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ty/main/assets/badge/v0.json  
[badge-pytest]: https://img.shields.io/badge/pytest-32%20passed-1baf7a
[badge-coverage]: https://img.shields.io/badge/coverage-98%25-brightgreen
[badge-pyscn]: https://img.shields.io/badge/pyscn-A-brightgreen
[badge-bandit]: https://img.shields.io/badge/security-bandit-yellow.svg

[link-license]: https://github.com/Classiques-Libres/edition-tools?tab=GPL-3.0-1-ov-file
[link-website]: https://github.com/Classiques-Libres/edition-tools
[link-python]: https://www.python.org/
[link-uv]: https://github.com/astral-sh/uv
[link-ruff]: https://github.com/astral-sh/ruff
[link-ty]: https://github.com/astral-sh/ty
[link-pytest]: https://github.com/pytest-dev/pytest
[link-coverage]: https://github.com/pytest-dev/pytest-cov
[link-pyscn]: https://github.com/ludo-technologies/pyscn
[link-bandit]: https://github.com/PyCQA/bandit
