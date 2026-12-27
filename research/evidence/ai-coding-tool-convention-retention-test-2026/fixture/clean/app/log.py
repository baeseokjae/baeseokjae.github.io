"""Structured logging helpers.

Every module logs through this module so the service has one output format.
"""

import logging

_LOGGER = logging.getLogger("sample")


def info(message, **fields):
    _LOGGER.info("%s %s", message, fields)


def warning(message, **fields):
    _LOGGER.warning("%s %s", message, fields)
