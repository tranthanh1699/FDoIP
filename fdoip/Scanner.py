"""
DoIP Device Scanner - High-level API for device discovery
"""
import socket
import time
import logging
from typing import List, Tuple, Dict, Optional
from .DoIP import DoIPHeader
from .constants import (
    DOIP_UDP_PORT,
    DOIP_VEHICLE_IDENTIFICATION_REQUEST,
    DOIP_VEHICLE_ANNOUNCEMENT_MESSAGE,
    DEFAULT_SCAN_TIMEOUT,
    DEFAULT_BROADCAST_ADDRESS,
    DEFAULT_UDP_BUFFER_SIZE,
)

logger = logging.getLogger(__name__)


class DoIPScanner:
    """High-level API for scanning DoIP devices on network"""
    
    def __init__(
        self,
        timeout: float = DEFAULT_SCAN_TIMEOUT,
        broadcast_ip: str = DEFAULT_BROADCAST_ADDRESS,
        port: int = DOIP_UDP_PORT,
        bind_port: Optional[int] = None
    ):
        """
        Initialize DoIP scanner.
        
        Args:
            timeout: Scan timeout in seconds (default: 10s)
            broadcast_ip: Broadcast address (default: 255.255.255.255)
            port: UDP port (default: 13400)
            bind_port: Local port to bind (default: same as port, use 0 for ephemeral)
        """
        self.timeout = timeout
        self.broadcast_ip = broadcast_ip
        self.port = port
        self.bind_port = bind_port if bind_port is not None else port
        self.bind_ip = None
    
    def scan(self) -> List[Tuple[str, Dict]]:
        """
        Scan network for DoIP devices.
        
        Returns:
            List of tuples: [(ip, info_dict), ...]
            where info_dict contains: vin, logical_addr, mac_address, gid, source_ip
        
        Example:
            scanner = DoIPScanner(timeout=10.0)
            devices = scanner.scan()
            for ip, info in devices:
                print(f"{ip}: VIN={info['vin']}")
        """
        results = {}
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        
        try:
            # Configure socket
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.settimeout(0.5)  # 0.5s per recv, not total timeout
            
            # Bind to DoIP port to receive responses
            # Use SO_REUSEADDR to allow multiple binds
            bind_address = (self.bind_ip or "", self.bind_port)
            try:
                sock.bind(bind_address)
                logger.debug(f"Bound to port {self.bind_port}")
            except OSError as e:
                # If port is busy, use any port
                logger.warning(f"Port {self.bind_port} busy, using ephemeral port: {e}")
                sock.bind((self.bind_ip or "", 0))
                bind_address = sock.getsockname()
                logger.debug(f"Bound to {bind_address}")
            
            # Build and send Vehicle ID Request
            request = DoIPHeader(payload_type=DOIP_VEHICLE_IDENTIFICATION_REQUEST).build(0)
            target = (self.broadcast_ip, self.port)
            logger.info(f"Sending DoIP VID Request to {target}: {request.hex().upper()}")
            sent = sock.sendto(request, target)
            logger.info(f"Sent {sent} bytes")
            
            # Get local source IP that was used
            local_ip = sock.getsockname()[0]
            logger.debug(f"Using source IP: {local_ip}")
            
            # Listen for responses
            end_time = time.time() + self.timeout
            logger.info(f"Listening for responses (timeout: {self.timeout}s)...")
            
            while time.time() < end_time:
                try:
                    data, addr = sock.recvfrom(DEFAULT_UDP_BUFFER_SIZE)
                    ip = addr[0]
                    logger.debug(f"Received {len(data)} bytes from {ip}")
                    
                    # Parse DoIP message
                    try:
                        header, payload = DoIPHeader.parse(data)
                        logger.debug(f"DoIP header: type=0x{header.payload_type:04X}, len={header.payload_length}")
                    except ValueError as e:
                        logger.debug(f"Invalid DoIP packet from {ip}: {e}")
                        continue
                    
                    # Process Vehicle ID Response
                    if header.payload_type == DOIP_VEHICLE_ANNOUNCEMENT_MESSAGE and len(payload) >= 32:
                        if ip not in results:
                            results[ip] = self._parse_vehicle_info(payload)
                            results[ip]['source_ip'] = local_ip  # Add detected source IP
                            logger.info(f"Found device at {ip}: VIN={results[ip]['vin']}")
                
                except socket.timeout:
                    continue  # Keep listening until end_time
                except OSError as e:
                    logger.error(f"Socket error: {e}")
                    break
            
            logger.info(f"Scan complete. Found {len(results)} device(s)")
        
        finally:
            sock.close()
        
        return sorted(results.items())
    
    def _parse_vehicle_info(self, payload: bytes) -> Dict:
        """
        Parse Vehicle Identification Response payload.
        
        Args:
            payload: DoIP VID response payload
        
        Returns:
            dict with keys: vin, logical_addr, mac_address, gid
        """
        return {
            'vin': payload[0:17].decode('ascii', errors='ignore').strip('\x00'),
            'logical_addr': int.from_bytes(payload[17:19], 'big'),
            'mac_address': payload[19:25].hex().upper(),
            'gid': payload[25:31].hex().upper(),
        }


def scan_devices(
    timeout: float = DEFAULT_SCAN_TIMEOUT,
    broadcast_ip: str = DEFAULT_BROADCAST_ADDRESS,
    port: int = DOIP_UDP_PORT
) -> List[Tuple[str, Dict]]:
    """
    Simple function to scan for DoIP devices (convenience wrapper).
    
    Args:
        timeout: Scan timeout in seconds (default: 10s)
        broadcast_ip: Broadcast address (default: 255.255.255.255)
        port: UDP port (default: 13400)
    
    Returns:
        List of tuples: [(ip, info_dict), ...]
        where info_dict contains: vin, logical_addr, mac_address, gid, source_ip
    
    Example:
        # Simple usage
        devices = scan_devices()
        
        # Custom timeout
        devices = scan_devices(timeout=15.0)
        
        # Custom port
        devices = scan_devices(port=13401)
    """
    scanner = DoIPScanner(timeout=timeout, broadcast_ip=broadcast_ip, port=port)
    return scanner.scan()

