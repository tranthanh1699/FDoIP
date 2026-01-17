"""
Custom Exception Classes for DoIP Protocol
Provides specific exceptions for DoIP protocol errors and diagnostic NACKs
"""

from typing import Optional


class InvalidAddressError(ValueError):
    """
    Exception raised when a DoIP address is invalid.
    
    DoIP addresses must be 16-bit unsigned integers (0x0000 - 0xFFFF).
    This is raised when:
    - Address is negative
    - Address exceeds 0xFFFF (65535)
    - Address format is invalid
    
    Attributes:
        address_type: Type of address (e.g., 'source', 'target')
        invalid_value: The invalid value that was provided
    """
    
    def __init__(self, address_type: str, invalid_value, message: Optional[str] = None):
        """
        Initialize invalid address error.
        
        Args:
            address_type: Type of address ('source' or 'target')
            invalid_value: The invalid value provided
            message: Custom error message (auto-generated if None)
        """
        if message is None:
            message = (
                f"Invalid {address_type} address: {invalid_value}. "
                f"DoIP addresses must be 16-bit unsigned integers (0x0000-0xFFFF)."
            )
        super().__init__(message)
        self.address_type = address_type
        self.invalid_value = invalid_value


class DoIPProtocolError(Exception):
    """
    Base exception class for DoIP protocol-level errors.
    
    Raised when a DoIP generic header NACK or other protocol violation occurs.
    """
    
    def __init__(self, message: str, nack_code: Optional[int] = None):
        """
        Initialize DoIP protocol error.
        
        Args:
            message: Human-readable error message
            nack_code: DoIP NACK code if applicable
        """
        super().__init__(message)
        self.nack_code = nack_code


class DiagnosticNackError(DoIPProtocolError):
    """
    Exception raised when a Diagnostic Message Negative Acknowledgement is received.
    
    This indicates that the ECU rejected the diagnostic message for reasons such as:
    - Invalid source address
    - Unknown target address  
    - Message too large
    - Target unreachable
    - Transport protocol error
    
    Attributes:
        nack_code: NACK code from Table 26 of ISO 13400
        src_addr: Source logical address from NACK message
        tgt_addr: Target logical address from NACK message
        message: Human-readable error description
    """
    
    # NACK Code descriptions from ISO 13400 Table 26
    NACK_DESCRIPTIONS = {
        0x02: "Invalid Source Address",
        0x03: "Unknown Target Address",
        0x04: "Diagnostic Message Too Large",
        0x05: "Out of Memory",
        0x06: "Target Unreachable",
        0x07: "Unknown Network",
        0x08: "Transport Protocol Error",
    }
    
    def __init__(
        self, 
        nack_code: int, 
        src_addr: int, 
        tgt_addr: int, 
        message: Optional[str] = None
    ):
        """
        Initialize diagnostic NACK error.
        
        Args:
            nack_code: NACK code from ECU (0x02-0x08)
            src_addr: Source logical address from NACK response
            tgt_addr: Target logical address from NACK response
            message: Optional custom message (auto-generated if None)
        """
        self.nack_code = nack_code
        self.src_addr = src_addr
        self.tgt_addr = tgt_addr
        
        # Generate message if not provided
        if message is None:
            nack_desc = self.NACK_DESCRIPTIONS.get(
                nack_code, 
                f"Unknown NACK Code 0x{nack_code:02X}"
            )
            message = (
                f"Diagnostic NACK received: {nack_desc} "
                f"(Code: 0x{nack_code:02X}, Src: 0x{src_addr:04X}, Tgt: 0x{tgt_addr:04X})"
            )
        
        super().__init__(message, nack_code)
    
    def __str__(self) -> str:
        """Return formatted error string."""
        return f"DiagnosticNackError: {self.args[0]}"
    
    def __repr__(self) -> str:
        """Return detailed representation."""
        return (
            f"DiagnosticNackError(nack_code=0x{self.nack_code:02X}, "
            f"src_addr=0x{self.src_addr:04X}, tgt_addr=0x{self.tgt_addr:04X})"
        )


class RoutingActivationError(DoIPProtocolError):
    """
    Exception raised when routing activation fails.
    
    This indicates that the ECU rejected the routing activation request.
    Common reasons include:
    - Unknown source address
    - All sockets already active
    - Missing authentication
    - Unsupported activation type
    - TLS required but not used
    
    Attributes:
        response_code: Response code from Table 49 of ISO 13400
        message: Human-readable error description
    """
    
    # Response code descriptions from ISO 13400 Table 49
    RESPONSE_DESCRIPTIONS = {
        0x00: "Denied - Unknown Source Address",
        0x01: "Denied - All Sockets Registered and Active",
        0x02: "Denied - Source Address Does Not Match",
        0x03: "Denied - Source Address Already Registered",
        0x04: "Denied - Missing Authentication",
        0x05: "Denied - Rejected Confirmation",
        0x06: "Denied - Unsupported Activation Type",
        0x07: "Denied - TLS Required",
        0x10: "Success - Routing Activated",
        0x11: "Success - Confirmation Required",
    }
    
    def __init__(self, response_code: int, message: Optional[str] = None):
        """
        Initialize routing activation error.
        
        Args:
            response_code: Response code from routing activation response (0x00-0x11)
            message: Optional custom message (auto-generated if None)
        """
        self.response_code = response_code
        
        # Generate message if not provided
        if message is None:
            response_desc = self.RESPONSE_DESCRIPTIONS.get(
                response_code,
                f"Unknown Response Code 0x{response_code:02X}"
            )
            message = f"Routing activation failed: {response_desc} (Code: 0x{response_code:02X})"
        
        super().__init__(message, response_code)
    
    def __str__(self) -> str:
        """Return formatted error string."""
        return f"RoutingActivationError: {self.args[0]}"
    
    def __repr__(self) -> str:
        """Return detailed representation."""
        return f"RoutingActivationError(response_code=0x{self.response_code:02X})"


class GenericHeaderNackError(DoIPProtocolError):
    """
    Exception raised when a Generic DoIP Header NACK is received.
    
    This indicates a problem with the DoIP protocol header itself.
    Common reasons include:
    - Incorrect pattern format
    - Unknown payload type
    - Message too large
    - Out of memory
    - Invalid payload length
    
    Attributes:
        nack_code: NACK code from Table 19 of ISO 13400
        message: Human-readable error description
    """
    
    # NACK Code descriptions from ISO 13400 Table 19
    NACK_DESCRIPTIONS = {
        0x00: "Incorrect Pattern Format",
        0x01: "Unknown Payload Type",
        0x02: "Message Too Large",
        0x03: "Out of Memory",
        0x04: "Invalid Payload Length",
    }
    
    def __init__(self, nack_code: int, message: Optional[str] = None):
        """
        Initialize generic header NACK error.
        
        Args:
            nack_code: NACK code from ECU (0x00-0x04)
            message: Optional custom message (auto-generated if None)
        """
        self.nack_code = nack_code
        
        # Generate message if not provided
        if message is None:
            nack_desc = self.NACK_DESCRIPTIONS.get(
                nack_code,
                f"Unknown NACK Code 0x{nack_code:02X}"
            )
            message = f"DoIP Generic Header NACK: {nack_desc} (Code: 0x{nack_code:02X})"
        
        super().__init__(message, nack_code)
    
    def __str__(self) -> str:
        """Return formatted error string."""
        return f"GenericHeaderNackError: {self.args[0]}"
    
    def __repr__(self) -> str:
        """Return detailed representation."""
        return f"GenericHeaderNackError(nack_code=0x{self.nack_code:02X})"
