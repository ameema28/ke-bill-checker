"""configure_logging adds our console handler only when no handler would print our lines.

Why: on Vercel the root logger already has the platform's handler. With ours
as well, every line appeared twice in the Vercel log (live check 15).
"""
import logging

import pytest

from app.core.logging import configure_logging, logger

root = logging.getLogger()


def remove_all_handlers():
    """Empty our logger and the root logger.

    Called inside the test body: pytest adds its own capture handlers to the
    root when the body starts, after fixtures have run.
    """
    for one_logger in (logger, root):
        for handler in list(one_logger.handlers):
            one_logger.removeHandler(handler)


@pytest.fixture(autouse=True)
def restore_loggers():
    """Put both loggers back as they were, so later tests still capture logs."""
    saved = (list(logger.handlers), logger.level, list(root.handlers))
    yield
    remove_all_handlers()
    our_handlers, our_level, root_handlers = saved
    for handler in our_handlers:
        logger.addHandler(handler)
    logger.setLevel(our_level)
    for handler in root_handlers:
        root.addHandler(handler)


def test_no_handler_is_added_when_the_root_already_has_one():
    remove_all_handlers()
    root.addHandler(logging.NullHandler())  # stands in for Vercel's handler

    configure_logging("INFO")

    assert logger.handlers == []


def test_exactly_one_handler_is_added_when_there_is_none_anywhere():
    remove_all_handlers()

    configure_logging("INFO")
    configure_logging("INFO")  # a second create_app() must not add another

    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0], logging.StreamHandler)


def test_our_lines_still_reach_the_root_logger():
    # caplog listens on the root, so propagation must stay on.
    assert logger.propagate is True
