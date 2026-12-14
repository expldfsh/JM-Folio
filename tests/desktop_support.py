"""Replace an external dependency for the lifetime of one desktop test."""
from unittest.mock import patch


def patch_for_test(case, target, value):
    change = patch(target, value)
    case.addCleanup(change.stop)
    return change.start()
