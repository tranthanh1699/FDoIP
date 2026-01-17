"""
DoIP Session Management for TCP connections.
Handles DoIP protocol communication over TCP sockets.
"""

import socket
import struct
import logging
from typing import Optional, Tuple

from .DoIP import DoIPHeader
from .constants import (
    DOIP_DIAGNOSTIC_MESSAGE,
    DOIP_TCP_PORT,
    DOIP_ROUTING_ACTIVATION_REQUEST,
    DOIP_ROUTING_ACTIVATION_RESPONSE,
    DOIP_ALIVE_CHECK_REQUEST,
    DOIP_ALIVE_CHECK_RESPONSE,
    DOIP_DIAGNOSTIC_MESSAGE_POSITIVE_ACK,
    DOIP_DIAGNOSTIC_MESSAGE_NEGATIVE_ACK,
    DOIP_GENERIC_HEADER_NACK,
    ROUTING_ACTIVATION_TYPE_DEFAULT,
    ROUTING_ACTIVATION_RESPONSE_SUCCESS,
    ROUTING_ACTIVATION_RESPONSE_CONFIRMATION_REQUIRED,
    DEFAULT_TCP_TIMEOUT,
    DEFAULT_TCP_BUFFER_SIZE,
)
from .exceptions import (
    DoIPProtocolError,
    DiagnosticNackError,
    RoutingActivationError,
    GenericHeaderNackError,
)

# Module logger
logger = logging.getLogger(__name__)


class DoIPSession:
    """
    Manages a DoIP TCP session with automatic message framing.
    Handles sending/receiving DoIP messages over TCP.
    """

    def __init__(
        self,
        host: str,
        port: int = DOIP_TCP_PORT,
        source_address: int = 0x0E00,
        target_address: int = 0x1000,
        timeout: float = DEFAULT_TCP_TIMEOUT,
    ):
        """
        Initialize DoIP session configuration.

        Args:
            host: Target IP address
            port: DoIP TCP port (default: 13400)
            source_address: Source logical address (default: 0x0E00)
            target_address: Target logical address (default: 0x1000)
            timeout: Socket timeout in seconds (default: 3.0)
        """
        # Validate addresses (must be 16-bit unsigned integers)
        self._validate_address(source_address, "source")
        self._validate_address(target_address, "target")
        
        self.host = host
        self.port = port
        self.source_address = source_address
        self.target_address = target_address
        self.timeout = timeout
        self.socket: Optional[socket.socket] = None
        self._connected = False
        self._routing_active = False
        
        logger.debug(
            f"DoIPSession initialized: host={host}, port={port}, "
            f"src=0x{source_address:04X}, tgt=0x{target_address:04X}, timeout={timeout}s"
        )

    def connect(self) -> bool:
        """
        Establish TCP connection to DoIP device.

        Returns:
            True if connection successful, False otherwise
        """
        if self._connected:
            logger.debug(f"Already connected to {self.host}:{self.port}")
            return True

        try:
            logger.info(f"Connecting to {self.host}:{self.port}...")
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(self.timeout)
            self.socket.connect((self.host, self.port))
            self._connected = True
            logger.info(f"Successfully connected to {self.host}:{self.port}")
            return True
        except OSError as e:
            logger.error(f"Failed to connect to {self.host}:{self.port}: {e}")
            if self.socket:
                self.socket.close()
                self.socket = None
            self._connected = False
            raise ConnectionError(f"Failed to connect to {self.host}:{self.port}: {e}")

    def disconnect(self):
        """Close the TCP connection."""
        if self.socket:
            try:
                logger.info(f"Disconnecting from {self.host}:{self.port}")
                self.socket.close()
            except Exception as e:
                logger.warning(f"Error during disconnect: {e}")
            self.socket = None
        self._connected = False
        self._routing_active = False
        logger.debug("Session disconnected")

    def activate_routing(self, activation_type: int = 0x00) -> bool:
        """
        Send DoIP Routing Activation Request.

        Args:
            activation_type: 0x00 = Default, 0x01 = WWH-OBD, 0xE0 = Central Security

        Returns:
            True if activation successful (0x10), False otherwise

        Raises:
            ConnectionError: If not connected
            RoutingActivationError: If activation is denied by ECU
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        logger.info(f"Requesting routing activation (type=0x{activation_type:02X})...")
        
        # Build routing activation payload
        payload = (
            struct.pack("!H", self.source_address) +  # Source address
            bytes([activation_type]) +                 # Activation type
            b'\x00\x00\x00\x00'                       # Reserved (OEM specific)
        )

        # Send request
        self.send_doip_raw(payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)
        logger.debug(f"Sent routing activation request: {payload.hex().upper()}")

        # Wait for response
        header, resp_payload = self.recv_doip_message()

        if not header or header.payload_type != DOIP_ROUTING_ACTIVATION_RESPONSE:
            logger.error(f"Invalid routing activation response: header={header}")
            return False

        # Parse response (at least 9 bytes expected)
        if len(resp_payload) < 9:
            logger.error(f"Routing activation response too short: {len(resp_payload)} bytes")
            return False
        
        # Response format: client_addr(2) + logical_addr(2) + response_code(1) + reserved(4)
        client_addr = struct.unpack("!H", resp_payload[0:2])[0]
        logical_addr = struct.unpack("!H", resp_payload[2:4])[0]
        response_code = resp_payload[4]
        
        # Response code descriptions from ISO 13400 Table 49
        response_codes = {
            0x00: "Denied - Unknown Source Address",
            0x01: "Denied - All Sockets Registered Active",
            0x02: "Denied - SA Does Not Match",
            0x03: "Denied - SA Already Registered",
            0x04: "Denied - Missing Authentication",
            0x05: "Denied - Rejected Confirmation",
            0x06: "Denied - Unsupported Activation Type",
            0x07: "Denied - Requires TLS",
            0x10: "Success - Routing Activated",
            0x11: "Success - Confirmation Required",
        }
        
        response_desc = response_codes.get(response_code, f"Unknown (0x{response_code:02X})")
        
        logger.info(
            f"Routing activation response: {response_desc} "
            f"[Code: 0x{response_code:02X}, Client: 0x{client_addr:04X}, ECU: 0x{logical_addr:04X}]"
        )
        
        # Check for success codes
        if response_code == 0x10:  # Success
            self._routing_active = True
            logger.info("Routing successfully activated")
            return True
        elif response_code == 0x11:  # Confirmation required (also success)
            self._routing_active = True
            logger.info("Routing activated with confirmation required")
            return True
        else:
            # Activation denied
            self._routing_active = False
            logger.error(f"Routing activation denied: {response_desc}")
            raise RoutingActivationError(response_code)

    def deactivate_routing(self) -> bool:
        """
        Send DoIP Routing Deactivation Request.

        Returns:
            True if deactivation successful, False otherwise

        Raises:
            ConnectionError: If not connected
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        logger.info("Deactivating routing...")
        
        # Build routing deactivation payload (activation type = 0x01)
        payload = (
            struct.pack("!H", self.source_address) +  # Source address
            b'\x01' +                                 # Deactivation type
            b'\x00\x00\x00\x00'                       # Reserved
        )

        # Send request
        self.send_doip_raw(payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)

        # Wait for response
        header, resp_payload = self.recv_doip_message()

        if not header or header.payload_type != DOIP_ROUTING_ACTIVATION_RESPONSE:
            logger.warning("Invalid deactivation response")
            self._routing_active = False
            return False
        
        self._routing_active = False
        logger.info("Routing deactivated")
        return True

    def send_alive_check_response(self) -> int:
        """
        Send DoIP Alive Check Response.

        Returns:
            Number of bytes sent

        Raises:
            ConnectionError: If not connected
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        logger.debug(f"Sending Alive Check Response (src=0x{self.source_address:04X})")
        
        # Alive check response has source address as payload
        payload = struct.pack("!H", self.source_address)
        bytes_sent = self.send_doip_raw(payload, payload_type=DOIP_ALIVE_CHECK_RESPONSE)
        
        logger.debug(f"Sent Alive Check Response: {bytes_sent} bytes")
        return bytes_sent

    @property
    def routing_active(self) -> bool:
        """Check if routing is currently active."""
        return self._routing_active

    def is_connected(self) -> bool:
        """Check if session is connected."""
        return self._connected and self.socket is not None

    def send_diagnostic(self, uds_payload: bytes, src_addr: Optional[int] = None, tgt_addr: Optional[int] = None) -> int:
        """
        Send UDS diagnostic message over DoIP.

        Args:
            uds_payload: UDS service payload (e.g., bytes([0x22, 0xF1, 0x90]))
            src_addr: Override source address (optional)
            tgt_addr: Override target address (optional)

        Returns:
            Number of bytes sent

        Raises:
            ConnectionError: If not connected
            OSError: On send failure
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        src = src_addr if src_addr is not None else self.source_address
        tgt = tgt_addr if tgt_addr is not None else self.target_address

        # Build DoIP diagnostic message payload: src_addr + tgt_addr + uds
        payload = struct.pack("!HH", src, tgt) + uds_payload

        logger.info(f"TX [0x{src:04X} → 0x{tgt:04X}]: {uds_payload.hex().upper()}")
        
        # Build DoIP header
        header = DoIPHeader(payload_type=DOIP_DIAGNOSTIC_MESSAGE)
        message = header.build(len(payload)) + payload

        bytes_sent = self.socket.sendall(message) or len(message)
        logger.debug(f"Sent {bytes_sent} bytes total (DoIP header + payload)")
        return bytes_sent

    def send_doip_raw(self, payload: bytes, payload_type: int = DOIP_DIAGNOSTIC_MESSAGE) -> int:
        """
        Send raw DoIP message with custom payload type.

        Args:
            payload: DoIP payload bytes
            payload_type: DoIP payload type (default: 0x8001)

        Returns:
            Number of bytes sent

        Raises:
            ConnectionError: If not connected
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        header = DoIPHeader(payload_type=payload_type)
        message = header.build(len(payload)) + payload

        logger.debug(f"Sending DoIP message: type=0x{payload_type:04X}, payload={payload.hex().upper()}")
        
        return self.socket.sendall(message) or len(message)

    def recv_doip_message(self, max_alive_checks: int = 5) -> Tuple[Optional[DoIPHeader], Optional[bytes]]:
        """
        Receive one DoIP message from socket.
        
        Automatically handles Alive Check Requests by responding and continuing to wait.

        Args:
            max_alive_checks: Maximum number of alive checks to handle automatically (default: 5)

        Returns:
            Tuple of (DoIPHeader, payload_bytes) or (None, None) on timeout/error

        Raises:
            ConnectionError: If not connected
            ValueError: If DoIP header is invalid
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        alive_check_count = 0
        
        while True:
            # Receive DoIP header (8 bytes)
            header_bytes = self._recv_exact(8)
            if len(header_bytes) < 8:
                logger.debug("Timeout or connection closed while receiving header")
                return None, None

            # Parse header
            header, _ = DoIPHeader.parse(header_bytes)
            
            logger.debug(
                f"Received DoIP message: Type=0x{header.payload_type:04X}, Length={header.payload_length}"
            )

            # Receive payload
            payload = self._recv_exact(header.payload_length)
            
            # Handle Alive Check Request automatically
            if header.payload_type == DOIP_ALIVE_CHECK_REQUEST:
                alive_check_count += 1
                logger.info(f"Received Alive Check Request ({alive_check_count}/{max_alive_checks})")
                
                if alive_check_count > max_alive_checks:
                    logger.warning(f"Exceeded max alive checks ({max_alive_checks}), returning to caller")
                    return header, payload
                
                # Send alive check response and continue waiting
                try:
                    self.send_alive_check_response()
                except Exception as e:
                    logger.error(f"Failed to send alive check response: {e}")
                    return None, None
                
                # Continue loop to receive next message
                continue
            
            # For all other message types, return to caller
            return header, payload

    def recv_diagnostic_response(self, max_retries: int = 3) -> Optional[Tuple[int, int, bytes]]:
        """
        Receive DoIP diagnostic message response.
        
        Automatically handles:
        - Alive Check Requests (responds and continues waiting)
        - Diagnostic Positive ACKs (logs and continues waiting)
        - Diagnostic Negative ACKs (raises DiagnosticNackError)
        - Generic Header NACKs (raises GenericHeaderNackError)

        Args:
            max_retries: Maximum number of non-diagnostic messages to handle (default: 3)

        Returns:
            Tuple of (source_addr, target_addr, uds_payload) or None on timeout/error

        Raises:
            ConnectionError: If not connected
            DiagnosticNackError: If diagnostic NACK received
            GenericHeaderNackError: If generic header NACK received
        """
        retry_count = 0
        
        while retry_count < max_retries:
            header, payload = self.recv_doip_message()

            if not header or not payload:
                logger.debug("Timeout or no response received")
                return None

            # Handle Generic Header NACK (0x0000)
            if header.payload_type == DOIP_GENERIC_HEADER_NACK:
                if len(payload) >= 1:
                    nack_code = payload[0]
                    logger.error(f"Received Generic Header NACK: code=0x{nack_code:02X}")
                    raise GenericHeaderNackError(nack_code)
                else:
                    logger.error("Received malformed Generic Header NACK")
                    raise DoIPProtocolError("Malformed Generic Header NACK")

            # Handle Diagnostic Negative ACK (0x8003)
            if header.payload_type == DOIP_DIAGNOSTIC_MESSAGE_NEGATIVE_ACK:
                if len(payload) >= 5:
                    src_addr = struct.unpack("!H", payload[0:2])[0]
                    tgt_addr = struct.unpack("!H", payload[2:4])[0]
                    nack_code = payload[4]
                    
                    logger.error(
                        f"RX NACK [0x{src_addr:04X} → 0x{tgt_addr:04X}]: "
                        f"code=0x{nack_code:02X}"
                    )
                    raise DiagnosticNackError(nack_code, src_addr, tgt_addr)
                else:
                    logger.error("Received malformed Diagnostic NACK")
                    raise DoIPProtocolError("Malformed Diagnostic NACK")

            # Handle Diagnostic Positive ACK (0x8002) - log and continue waiting
            if header.payload_type == DOIP_DIAGNOSTIC_MESSAGE_POSITIVE_ACK:
                if len(payload) >= 5:
                    src_addr = struct.unpack("!H", payload[0:2])[0]
                    tgt_addr = struct.unpack("!H", payload[2:4])[0]
                    ack_code = payload[4]
                    logger.debug(
                        f"RX Positive ACK [0x{src_addr:04X} → 0x{tgt_addr:04X}]: "
                        f"ack_code=0x{ack_code:02X}"
                    )
                # Continue waiting for actual diagnostic response
                retry_count += 1
                continue

            # Handle Diagnostic Message (0x8001) - the actual response we want
            if header.payload_type == DOIP_DIAGNOSTIC_MESSAGE:
                # Parse diagnostic payload: src_addr(2) + tgt_addr(2) + uds_data
                if len(payload) < 4:
                    logger.warning(f"Diagnostic response too short: {len(payload)} bytes")
                    return None

                src_addr = struct.unpack("!H", payload[0:2])[0]
                tgt_addr = struct.unpack("!H", payload[2:4])[0]
                uds_payload = payload[4:]

                logger.info(
                    f"RX [0x{src_addr:04X} → 0x{tgt_addr:04X}]: "
                    f"{uds_payload.hex().upper()}"
                )

                return src_addr, tgt_addr, uds_payload

            # Unknown or unexpected message type
            logger.warning(
                f"Received unexpected DoIP message type: 0x{header.payload_type:04X}, "
                f"retrying... ({retry_count + 1}/{max_retries})"
            )
            retry_count += 1

        logger.warning(f"Exceeded max retries ({max_retries}) waiting for diagnostic response")
        return None

    def _recv_exact(self, size: int) -> bytes:
        """
        Receive exactly `size` bytes from socket.

        Args:
            size: Number of bytes to receive

        Returns:
            Received bytes (may be less than size on timeout/disconnect)
        """
        data = b""
        while len(data) < size:
            try:
                chunk = self.socket.recv(size - len(data))
                if not chunk:
                    break
                data += chunk
            except socket.timeout:
                break
            except OSError:
                break
        return data

    def __enter__(self):
        """Context manager entry: connect to device."""
        self.connect()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit: disconnect."""
        self.disconnect()

    @staticmethod
    def _validate_address(address: int, address_type: str) -> None:
        """
        Validate that an address is a valid 16-bit unsigned integer.
        
        Args:
            address: Address value to validate
            address_type: Type of address ('source' or 'target') for error messages
        
        Raises:
            InvalidAddressError: If address is not in range 0x0000-0xFFFF
        """
        from .exceptions import InvalidAddressError
        
        if not isinstance(address, int):
            raise InvalidAddressError(
                address_type,
                address,
                f"Invalid {address_type} address: {address!r}. "
                f"Must be an integer, not {type(address).__name__}."
            )
        
        if address < 0 or address > 0xFFFF:
            raise InvalidAddressError(
                address_type,
                address,
                f"Invalid {address_type} address: 0x{address:X} ({address}). "
                f"Must be in range 0x0000-0xFFFF (0-65535)."
            )
    
    def __repr__(self):
        status = "connected" if self.is_connected() else "disconnected"
        routing = ", routing=active" if self._routing_active else ""
        return (
            f"DoIPSession(host={self.host!r}, port={self.port}, "
            f"src=0x{self.source_address:04X}, tgt=0x{self.target_address:04X}, "
            f"status={status}{routing})"
        )
