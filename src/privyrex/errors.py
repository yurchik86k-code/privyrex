class PrivacyError(Exception):
    """Sanitized base error; never includes input values or secret material."""

class PolicyError(PrivacyError):
    pass

class DataError(PrivacyError):
    pass

class KeyError(PrivacyError):
    pass
