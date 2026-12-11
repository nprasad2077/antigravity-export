"""Exceptions raised by the export pipeline."""


class ExportError(Exception):
    """A tool, input or environment problem that stopped the export.

    Content problems found by validation are not raised as exceptions; they
    are reported as failed checks instead.
    """
