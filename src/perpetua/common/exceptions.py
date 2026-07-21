class NonRetryableError(Exception):
    """
    Raised by an activity to indicate that the failure is terminal
    and should not be retried, regardless of remaining attempts.
    """
    pass


class StaleTaskException(Exception):
    """
    Raised when a workflow task completion is attempted but the task lease was reclaimed.
    """
    pass
