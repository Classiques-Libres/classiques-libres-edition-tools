# Copyright (C) 2026 Classiques Libres.
# This file is part of the Classiques Libres Toolbox project.
# https://github.com/Classiques-Libres/classiques-libres-edition-tools
# SPDX-License-Identifier: GPL-3.0-only
"""Interface for CLI Commands, Command Registry and command-side exit helpers."""

import logging
import sys
from abc import ABC, abstractmethod
from argparse import ArgumentParser, Namespace
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import NoReturn

from clet.errors import CletError, ReportedError
from clet.i18n import translator

# Messages come from the calling command's namespace (``_(key, ns)``).
_ = translator(None)


class CletCommand(ABC):
    """Interface for CLI Commands."""

    @abstractmethod
    def build_parser(self, parser: ArgumentParser) -> None:
        """Add the command's arguments to ``parser`` (``-h/--help`` is already added by the CLI)."""

    def get_description(self, short: bool = True) -> str:
        """Returns the command's description from the locale namespace of its module."""
        return _("description.short" if short else "description.long", type(self).__module__)

    @abstractmethod
    def main(self, args: Namespace) -> None:
        """Entry point for the Command. This is where the code goes."""

    def validate_arguments(self, args: Namespace) -> object:
        """Validate and resolve command arguments; override when argparse alone is not enough.

        Args:
            args: Parsed command-line arguments.

        Returns:
            The resolved arguments; by default ``args`` unchanged.
        """
        return args


def fail(message: str, logger: logging.Logger) -> NoReturn:
    """Log ``message`` as an error on ``logger`` and exit with status 1."""
    logger.error(message)
    sys.exit(1)


@contextmanager
def exit_on_error(logger: logging.Logger) -> Generator[None]:
    """Exit 1 on a CletError raised in the block, logging it unless reported."""
    try:
        yield
    except ReportedError:
        sys.exit(1)
    except CletError as error:
        fail(str(error), logger=logger)


def register_command[C: type[CletCommand]](name: str) -> Callable[[C], C]:
    """Command Registry decorator; the decorated class keeps its own type."""

    def decorator(cls: C) -> C:
        CMD_REGISTRY[name] = cls
        return cls

    return decorator


CMD_REGISTRY: dict[str, type[CletCommand]] = {}
