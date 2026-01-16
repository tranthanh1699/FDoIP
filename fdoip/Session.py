"""
DoIP Session Management for TCP connections.
Handles DoIP protocol communication over TCP sockets.
"""

import socket
import struct
from typing import Optional, Tuple

from .DoIP import DoIPHeader
from .constants import (
    DOIP_DIAGNOSTIC_MESSAGE,
    DOIP_TCP_PORT,
    DOIP_ROUTING_ACTIVATION_REQUEST,
    DOIP_ROUTING_ACTIVATION_RESPONSE,
    DOIP_ALIVE_CHECK_REQUEST,
    DOIP_ALIVE_CHECK_RESPONSE,
    ROUTING_ACTIVATION_TYPE_DEFAULT,
    ROUTING_ACTIVATION_RESPONSE_SUCCESS,
    DEFAULT_TCP_TIMEOUT,
    DEFAULT_TCP_BUFFER_SIZE,
)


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
        self.host = host
        self.port = port
        self.source_address = source_address
        self.target_address = target_address
        self.timeout = timeout
        self.socket: Optional[socket.socket] = None
        self._connected = False

    def connect(self) -> bool:
        """
        Establish TCP connection to DoIP device.

        Returns:
            True if connection successful, False otherwise
        """
        if self._connected:
            return True

        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(self.timeout)
            self.socket.connect((self.host, self.port))
            self._connected = True
            return True
        except OSError as e:
            if self.socket:
                self.socket.close()
                self.socket = None
            self._connected = False
            raise ConnectionError(f"Failed to connect to {self.host}:{self.port}: {e}")

    def disconnect(self):
        """Close the TCP connection."""
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
            self.socket = None
        self._connected = False

    def activate_routing(self, activation_type: int = 0x00) -> bool:
        """
        Send DoIP Routing Activation Request.

        Args:
            activation_type: 0x00 = Default, 0x01 = WWH-OBD, etc.

        Returns:
            True if activation successful, False otherwise

        Raises:
            ConnectionError: If not connected
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        # Build routing activation payload
        payload = (
            struct.pack("!H", self.source_address) +  # Source address
            bytes([activation_type]) +                 # Activation type
            b'\x00\x00\x00\x00'                       # Reserved (OEM specific)
        )

        # Send request
        self.send_doip_raw(payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)

        # Wait for response
        header, resp_payload = self.recv_doip_message()

        if not header or header.payload_type != DOIP_ROUTING_ACTIVATION_RESPONSE:
            return False

        # Parse response (at least 9 bytes expected)
        if len(resp_payload) >= 9:
            response_code = resp_payload[4]
            return response_code == 0x10  # 0x10 = Routing successfully activated

        return False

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

        # Build routing deactivation payload (activation type = 0x01)
        payload = (
            struct.pack("!H", self.source_address) +  # Source address
            b'\x01' +                                  # Deactivation type
            b'\x00\x00\x00\x00'                       # Reserved
        )

        # Send request
        self.send_doip_raw(payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)

        # Wait for response
        header, resp_payload = self.recv_doip_message()

        if not header or header.payload_type != DOIP_ROUTING_ACTIVATION_RESPONSE:
            return False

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

        # Alive check response has source address as payload
        payload = struct.pack("!H", self.source_address)
        return self.send_doip_raw(payload, payload_type=DOIP_ALIVE_CHECK_RESPONSE)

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

        # Build DoIP header
        header = DoIPHeader(payload_type=DOIP_DIAGNOSTIC_MESSAGE)
        message = header.build(len(payload)) + payload

        return self.socket.sendall(message) or len(message)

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

        return self.socket.sendall(message) or len(message)

    def recv_doip_message(self) -> Tuple[Optional[DoIPHeader], Optional[bytes]]:
        """
        Receive one DoIP message from socket.

        Returns:
            Tuple of (DoIPHeader, payload_bytes) or (None, None) on timeout/error

        Raises:
            ConnectionError: If not connected
            ValueError: If DoIP header is invalid
        """
        if not self.is_connected():
            raise ConnectionError("Not connected. Call connect() first.")

        # Receive DoIP header (8 bytes)
        header_bytes = self._recv_exact(8)
        if len(header_bytes) < 8:
            return None, None

        # Parse header
        header, _ = DoIPHeader.parse(header_bytes)

        # Receive payload
        payload = self._recv_exact(header.payload_length)

        return header, payload

    def recv_diagnostic_response(self) -> Optional[Tuple[int, int, bytes]]:
        """
        Receive DoIP diagnostic message response.

        Returns:
            Tuple of (source_addr, target_addr, uds_payload) or None on timeout/error

        Raises:
            ConnectionError: If not connected
        """
        header, payload = self.recv_doip_message()

        if not header or not payload:
            return None

        # Only process diagnostic messages
        if header.payload_type != DOIP_DIAGNOSTIC_MESSAGE:
            return None

        # Parse diagnostic payload: src_addr(2) + tgt_addr(2) + uds_data
        if len(payload) < 4:
            return None

        src_addr = struct.unpack("!H", payload[0:2])[0]
        tgt_addr = struct.unpack("!H", payload[2:4])[0]
        uds_payload = payload[4:]

        return src_addr, tgt_addr, uds_payload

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

    def __repr__(self):
        status = "connected" if self.is_connected() else "disconnected"
        return (
            f"DoIPSession(host={self.host!r}, port={self.port}, "
            f"src=0x{self.source_address:04X}, tgt=0x{self.target_address:04X}, "
            f"status={status})"
        )
