# fdoip/exceptions.py

class DoIPError(Exception):
    """Base class for DoIP errors"""
    pass

class ProtocolError(DoIPError):
    """Raised when protocol parsing fails (wrong version, length mismatch)"""
    pass

class ConnectionError(DoIPError):
    """Raised when TCP/UDP connection fails"""
    pass

class RoutingActivationError(DoIPError):
    """Raised when routing activation is rejected"""
    pass

class TimeoutError(DoIPError):
    """Raised when a request times out"""
    pass
