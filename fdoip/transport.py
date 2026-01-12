import socket
import time
import threading
from .protocol import DoIPHeader
from .exceptions import ConnectionError, ProtocolError, TimeoutError

class DoIPConnection:
    """
    Manages the TCP connection to a DoIP Gateway.
    Handles fragmentation and reliable reading of frames.
    """
    def __init__(self, target_ip: str, target_port: int = 13400, source_ip: str = None):
        self.target_ip = target_ip
        self.target_port = target_port
        self.source_ip = source_ip
        self.sock = None
        self._is_connected = False
        self._send_lock = threading.Lock()

    def connect(self):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            # Enable TCP Keep-Alive
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            
            # Bind to specific local interface if requested
            if self.source_ip:
                # bind((host, port)) -> port 0 means OS chooses ephemeral port
                try:
                    self.sock.bind((self.source_ip, 0))
                except socket.error as e:
                     raise ConnectionError(f"Failed to bind to source IP {self.source_ip}: {e}")

            self.sock.settimeout(5.0) 
            self.sock.connect((self.target_ip, self.target_port))
            self._is_connected = True
        except socket.error as e:
            self.disconnect()
            raise ConnectionError(f"Failed to connect to {self.target_ip}:{self.target_port}: {e}")

    def disconnect(self):
        if self.sock:
            try:
                self.sock.close()
            except:
                pass
        self._is_connected = False
        self.sock = None

    def send(self, data: bytes):
        if not self._is_connected or not self.sock:
            raise ConnectionError("Not connected")
        try:
            with self._send_lock:
                self.sock.sendall(data)
        except socket.error as e:
            self.disconnect()
            raise ConnectionError(f"Send failed: {e}")

    def read_frame(self, timeout=None):
        """
        Reads a complete DoIP frame.
        """
        if not self._is_connected or not self.sock:
            raise ConnectionError("Not connected")
            
        if timeout is not None:
            self.sock.settimeout(timeout)
            
        try:
            # 1. Read Header
            header_data = self._read_n_bytes(DoIPHeader.SIZE)
            if not header_data:
                # If we read 0 bytes, it might be a clean close or just no data yet if we were polling
                # But here we expect a frame.
                return None, None
                
            header = DoIPHeader.unpack(header_data)
            
            # 2. Read Payload
            payload_data = b''
            if header.payload_length > 0:
                payload_data = self._read_n_bytes(header.payload_length)
                if len(payload_data) < header.payload_length:
                     raise ConnectionError("Connection closed by peer during payload read")
                     
            return header, payload_data
            
        except socket.timeout:
            raise TimeoutError("Socket timed out")
        except socket.error as e:
            self.disconnect()
            raise ConnectionError(f"Socket error: {e}")
            
    def _read_n_bytes(self, n: int) -> bytes:
        data = b''
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                break 
            data += chunk
        return data

    @property
    def is_connected(self):
        return self._is_connected
