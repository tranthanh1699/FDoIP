# FDoIP - DoIP over Ethernet Library

A modular backend library for building and parsing DoIP (Diagnostics over IP) packets over Ethernet with strict layer separation. Each protocol layer is isolated in its own module under `fdoip/`.

**Protocol Stack**: `Ethernet II → IPv4 → UDP → DoIP → UDS`

## Design Philosophy

- **Layer Isolation**: Each layer only communicates through `send()` and `parse()` APIs
- **Byte-Only Core**: No socket handling in the library - pure byte manipulation
- **3-Tier Architecture**: Each layer has Header (metadata), Packet/Frame (container), and Layer (API)
- **UI-Friendly**: Designed for integration with GUI/CLI tools
- **Automotive Focus**: Implements ISO 13400 (DoIP) and ISO 14229 (UDS) standards

## Quick Start

### Option 1: High-Level DoIP Session (Recommended for TCP)

```python
from fdoip import DoIPSession

# Connect to DoIP device via TCP
with DoIPSession(
    host="192.168.1.100",
    source_address=0x0E00,  # Tester address
    target_address=0x1000,  # ECU address
) as session:
    # Send UDS ReadDataByIdentifier (0x22) for VIN (0xF190)
    session.send_diagnostic(bytes([0x22, 0xF1, 0x90]))
    
    # Receive response
    response = session.recv_diagnostic_response()
    if response:
        src, tgt, uds_data = response
        print(f"Response: {uds_data.hex().upper()}")
```

### Option 2: Low-Level Layer Stack (For Raw Ethernet Frames)

```python
from fdoip import EthernetLayer, IPv4Layer, UDPLayer, DoIPLayer, UDSLayer, UDSMessage

# Build the protocol stack (bottom-up)
eth = EthernetLayer("00:11:22:33:44:55", "AA:BB:CC:DD:EE:FF")
ip = IPv4Layer(eth, "192.168.0.10", "192.168.0.20")
udp = UDPLayer(ip, 13400, 13400)
doip = DoIPLayer(udp)
uds = UDSLayer(doip)

# Send UDS request (0x22 = ReadDataByIdentifier, F190 = VIN)
frame = uds.send(UDSMessage(0x22, bytes.fromhex("F190")))
# frame is now a complete raw Ethernet frame ready to send

# Parse received frame
parsed = uds.parse(frame)
print(f"Service: 0x{parsed.service_id:02X}, Data: {parsed.data.hex()}")

# Access lower layers from parsed message
print(f"Source IP: {parsed.doip.udp.ip.header.src_ip}")
print(f"DoIP Type: 0x{parsed.doip.header.payload_type:04X}")
```

### Advanced Examples

**Parse individual layers:**
```python
# Parse only Ethernet
eth_frame = eth.parse(raw_bytes)
print(f"Src MAC: {eth_frame.header.src_mac.hex()}")

# Parse up to IPv4
ip_packet = ip.parse(raw_bytes)
print(f"TTL: {ip_packet.header.ttl}")

# Parse up to DoIP
doip_msg = doip.parse(raw_bytes)
print(f"DoIP payload type: 0x{doip_msg.header.payload_type:04X}")
```

**Build without UDS (raw DoIP):**
```python
# Send custom DoIP payload
raw_doip_payload = bytes([0x00, 0x01, 0x02, 0x03])
frame = doip.send(raw_doip_payload, payload_type=0x8001)
```

**Convert helpers:**
```python
from fdoip.utils import mac_to_bytes, bytes_to_mac, ip_to_bytes, bytes_to_ip

mac_bytes = mac_to_bytes("AA:BB:CC:DD:EE:FF")  # or "AA-BB-CC-DD-EE-FF"
mac_str = bytes_to_mac(b'\xAA\xBB\xCC\xDD\xEE\xFF')  # "AA:BB:CC:DD:EE:FF"

ip_bytes = ip_to_bytes("192.168.1.1")
ip_str = bytes_to_ip(b'\xC0\xA8\x01\x01')  # "192.168.1.1"
```

## CLI Usage (main.py)

### Interactive Mode (Recommended)

The interactive CLI provides a guided workflow for DoIP testing:

```bash
python main.py interactive
# or simply:
python main.py
```

**Workflow:**
1. **Scan** for DoIP devices (UDP broadcast Vehicle Identification Request)
2. **Select** device by index from scan results
3. **Configure** source/target addresses for DoIP communication
4. **Connect** via TCP to the selected device
5. **Send** UDS commands and receive responses
6. **Repeat** or disconnect

**Features:**
- Lists all discovered devices with VIN, Logical Address, EID, GID
- Maintains persistent TCP session across multiple UDS commands
- Auto-parses responses (positive/negative)
- Clean error handling and user prompts

### Command-Line Mode

**Scan for devices:**
```bash
python main.py scan
python main.py scan --broadcast 192.168.1.255 --timeout 2.0 --retries 3
```

**Connect and send UDS:**
```bash
python main.py connect 192.168.1.100 --uds 22F190
python main.py connect 192.168.1.100 --source 0x0E00 --target 0x1000 --uds 1001
```

**Options:**
- `--broadcast`: Broadcast IP for scan (default: 255.255.255.255)
- `--timeout`: Scan timeout in seconds (default: 2.0)
- `--retries`: Number of scan retries (default: 2)
- `--source`: Source logical address in hex (default: 0x0E00)
- `--target`: Target logical address in hex (default: 0x1000)
- `--uds`: UDS payload in hex format

## Data Flow

Build (send):
`UDS.send -> DoIP.send -> UDP.send -> IPv4.send -> Ethernet.send -> bytes`

Parse (receive):
`Ethernet.parse -> IPv4.parse -> UDP.parse -> DoIP.parse -> UDS.parse`

## Architecture

### 3-Tier Layer Structure

Every protocol layer follows the same pattern with three components:

#### Tier 1: Header Class
- Contains metadata fields for the protocol header
- `build(payload_length) -> bytes`: Builds header bytes
- `parse(data: bytes) -> (Header, payload)`: Parses bytes into header + payload
- Example: `EthernetHeader`, `IPv4Header`, `UDPHeader`, `DoIPHeader`

#### Tier 2: Container Class  
- Combines header + payload into a complete packet/frame/message
- Optionally stores reference to lower layer (for context)
- `build() -> bytes`: Builds complete packet bytes
- `parse(data, lower_layer=None) -> Container`: Parses complete packet
- Example: `EthernetFrame`, `IPv4Packet`, `UDPPacket`, `DoIPMessage`, `UDSMessage`

#### Tier 3: Layer Class (Public API)
- High-level API for UI/applications
- Holds layer configuration and reference to lower layer
- `send(payload) -> bytes`: Wraps payload and delegates to lower layer
- `parse(frame) -> Container`: Parses frame through all layers
- Example: `EthernetLayer`, `IPv4Layer`, `UDPLayer`, `DoIPLayer`, `UDSLayer`

### Layer Chain Example

```python
# Build layer stack bottom-up
eth = EthernetLayer(src_mac, dst_mac)           # Layer 2
ip = IPv4Layer(eth, src_ip, dst_ip)             # Layer 3  
udp = UDPLayer(ip, src_port, dst_port)          # Layer 4
doip = DoIPLayer(udp)                           # Application
uds = UDSLayer(doip)                            # Diagnostic

# Send flows top-down through all layers
frame_bytes = uds.send(payload)  # Returns raw Ethernet frame
```

## API Reference

All classes are exported in [fdoip/\_\_init\_\_.py](fdoip/__init__.py) for direct import.

### Module Overview

| Module | Purpose | Classes |
|--------|---------|---------|
| [fdoip/Ethernet.py](fdoip/Ethernet.py) | Ethernet II frames | `EthernetHeader`, `EthernetFrame`, `EthernetLayer` |
| [fdoip/IPv4.py](fdoip/IPv4.py) | IPv4 packets | `IPv4Header`, `IPv4Packet`, `IPv4Layer` |
| [fdoip/UDP.py](fdoip/UDP.py) | UDP datagrams | `UDPHeader`, `UDPPacket`, `UDPLayer` |
| [fdoip/DoIP.py](fdoip/DoIP.py) | DoIP messages | `DoIPHeader`, `DoIPMessage`, `DoIPLayer` |
| [fdoip/UDS.py](fdoip/UDS.py) | UDS diagnostics | `UDSMessage`, `UDSLayer` |
| [fdoip/Session.py](fdoip/Session.py) | TCP session management | `DoIPSession` |
| [fdoip/utils.py](fdoip/utils.py) | Helper functions | Conversion & checksum utilities |

### Ethernet (`fdoip/Ethernet.py`)

**`EthernetHeader`** (dataclass)
- `dst_mac: bytes` - Destination MAC (6 bytes)
- `src_mac: bytes` - Source MAC (6 bytes)  
- `ethertype: int` - Protocol type (default: `0x0800` for IPv4)
- `build() -> bytes` - Returns 14-byte header
- `parse(frame: bytes) -> (EthernetHeader, payload: bytes)` - Static method

**`EthernetFrame`** (dataclass)
- `header: EthernetHeader` - Ethernet header
- `payload: bytes` - Upper layer data
- `build() -> bytes` - Returns complete frame
- `parse(frame: bytes) -> EthernetFrame` - Static method

**`EthernetLayer`** (API)
- `__init__(src_mac, dst_mac, ethertype=0x0800)` - MAC as string or bytes
- `send(payload: bytes) -> bytes` - Wraps payload, returns raw frame
- `parse(frame: bytes) -> EthernetFrame` - Unwraps frame

### IPv4 (`fdoip/IPv4.py`)

**`IPv4Header`** (dataclass)
- `src_ip: bytes` - Source IP (4 bytes)
- `dst_ip: bytes` - Destination IP (4 bytes)
- `ttl: int` - Time to live (default: 64)
- `protocol: int` - Upper protocol (default: 17 for UDP)
- `identification: int` - Fragment ID (default: 0)
- `flags: int` - IP flags (default: 2 = Don't Fragment)
- `fragment_offset: int` - Fragment offset (default: 0)
- `tos: int` - Type of service (default: 0)
- `checksum: int` - Header checksum (auto-calculated)
- `build(payload_length: int) -> bytes` - Returns 20-byte header with checksum
- `parse(data: bytes) -> (IPv4Header, payload: bytes)` - Static method

**`IPv4Packet`** (dataclass)
- `header: IPv4Header` - IPv4 header
- `payload: bytes` - Upper layer data
- `eth: EthernetFrame` - Optional lower layer reference
- `build() -> bytes` - Returns IP packet (header + payload)
- `parse(data: bytes, eth=None) -> IPv4Packet` - Static method

**`IPv4Layer`** (API)
- `__init__(ethernet, src_ip, dst_ip, ttl=64, identification=0, protocol=17)` - IP as string or bytes
- `send(payload: bytes) -> bytes` - Wraps in IPv4, delegates to Ethernet, returns raw frame
- `parse(frame: bytes) -> IPv4Packet` - Parses Ethernet frame, extracts IPv4 packet

### UDP (`fdoip/UDP.py`)

**`UDPHeader`** (dataclass)
- `src_port: int` - Source port
- `dst_port: int` - Destination port
- `length: int` - UDP length (auto-calculated)
- `checksum: int` - UDP checksum (always 0, not computed)
- `build(payload_length: int) -> bytes` - Returns 8-byte header
- `parse(data: bytes) -> (UDPHeader, payload: bytes)` - Static method

**`UDPPacket`** (dataclass)
- `header: UDPHeader` - UDP header
- `payload: bytes` - Upper layer data
- `ip: IPv4Packet` - Optional lower layer reference
- `build() -> bytes` - Returns UDP datagram
- `parse(data: bytes, ip=None) -> UDPPacket` - Static method

**`UDPLayer`** (API)
- `__init__(ipv4, src_port=13400, dst_port=13400)` - DoIP uses port 13400
- `send(payload: bytes) -> bytes` - Wraps in UDP, delegates to IPv4, returns raw frame
- `parse(frame: bytes) -> UDPPacket` - Parses through Ethernet & IPv4

### DoIP (`fdoip/DoIP.py`)

**Constants**
- `DIAGNOSTIC_MESSAGE = 0x8001` - Payload type for UDS diagnostics

**`DoIPHeader`** (dataclass)
- `protocol_version: int` - DoIP version (default: `0x02`)
- `inverse_version: int` - Bitwise inverse of version (auto-calculated)
- `payload_type: int` - Message type (default: `0x8001`)
- `payload_length: int` - Payload size (auto-calculated)
- `build(payload_length: int) -> bytes` - Returns 8-byte header
- `parse(data: bytes) -> (DoIPHeader, payload: bytes)` - Static method, validates version

**`DoIPMessage`** (dataclass)
- `header: DoIPHeader` - DoIP header
- `payload: bytes` - DoIP payload (e.g., UDS message)
- `udp: UDPPacket` - Optional lower layer reference
- `build() -> bytes` - Returns complete DoIP message
- `parse(data: bytes, udp=None) -> DoIPMessage` - Static method

**`DoIPLayer`** (API)
- `__init__(udp, protocol_version=0x02)`
- `send(payload: bytes, payload_type=DIAGNOSTIC_MESSAGE) -> bytes` - Wraps in DoIP, returns raw frame
- `parse(frame: bytes) -> DoIPMessage` - Parses through all lower layers

### UDS (`fdoip/UDS.py`)

**`UDSMessage`** (dataclass)
- `service_id: int` - UDS service ID (first byte)
- `data: bytes` - Service data (remaining bytes)
- `doip: DoIPMessage` - Optional lower layer reference
- `build() -> bytes` - Returns UDS payload (service_id + data)
- `parse(data: bytes, doip=None) -> UDSMessage` - Static method

**`UDSLayer`** (API)
- `__init__(doip, payload_type=DIAGNOSTIC_MESSAGE)`
- `send(uds_payload: bytes|UDSMessage, payload_type=None) -> bytes` - Accepts UDSMessage or raw bytes, returns raw frame
- `parse(frame: bytes) -> UDSMessage` - Parses complete stack from Ethernet to UDS

### Session Management (`fdoip/Session.py`)

**`DoIPSession`** - High-level TCP session manager

**Constructor:**
```python
DoIPSession(
    host: str,                      # Target IP address
    port: int = 13400,             # DoIP TCP port
    source_address: int = 0x0E00,  # Source logical address
    target_address: int = 0x1000,  # Target logical address
    timeout: float = 2.0           # Socket timeout
)
```

**Methods:**
- `connect() -> bool` - Establish TCP connection
- `disconnect()` - Close TCP connection
- `is_connected() -> bool` - Check connection status
- `send_diagnostic(uds_payload: bytes, src_addr=None, tgt_addr=None) -> int` - Send UDS message over DoIP
- `send_doip_raw(payload: bytes, payload_type=0x8001) -> int` - Send raw DoIP message
- `recv_doip_message() -> (DoIPHeader, bytes)` - Receive one DoIP message
- `recv_diagnostic_response() -> (src_addr, tgt_addr, uds_payload)` - Receive and parse UDS response

**Context Manager Support:**
```python
with DoIPSession(host="192.168.1.100") as session:
    session.send_diagnostic(bytes([0x22, 0xF1, 0x90]))
    response = session.recv_diagnostic_response()
```

**Features:**
- Automatic message framing (handles DoIP header/payload separation)
- Persistent TCP connection for multiple commands
- Dynamic address configuration
- Exception-safe cleanup with context manager
- Timeout handling for all socket operations

### Helpers (`fdoip/utils.py`)

**Address Conversion:**
- `mac_to_bytes(mac: str|bytes) -> bytes` - Converts MAC string ("AA:BB:CC:DD:EE:FF" or "AA-BB-CC-DD-EE-FF") to 6 bytes
- `bytes_to_mac(mac_bytes: bytes) -> str` - Converts 6 bytes to MAC string (colon-separated uppercase)
- `ip_to_bytes(ip: str|bytes) -> bytes` - Converts IP string ("192.168.1.1") to 4 bytes
- `bytes_to_ip(ip_bytes: bytes) -> str` - Converts 4 bytes to IP string

**Checksum:**
- `checksum16(data: bytes) -> int` - Calculates Internet checksum (RFC 1071) for IPv4 header

```python
# Example usage
from fdoip.utils import mac_to_bytes, bytes_to_mac, ip_to_bytes, bytes_to_ip

mac = mac_to_bytes("AA:BB:CC:DD:EE:FF")  # b'\xAA\xBB\xCC\xDD\xEE\xFF'
mac_str = bytes_to_mac(mac)              # "AA:BB:CC:DD:EE:FF"

ip = ip_to_bytes("192.168.1.100")       # b'\xC0\xA8\x01\x64'
ip_str = bytes_to_ip(ip)                # "192.168.1.100"
```

## fdoip Module Structure

```
fdoip/
├── __init__.py          # Exports all public classes
├── Ethernet.py          # Layer 2: Ethernet II
├── IPv4.py              # Layer 3: Internet Protocol v4
├── UDP.py               # Layer 4: User Datagram Protocol
├── DoIP.py              # Application: Diagnostics over IP
├── UDS.py               # Application: Unified Diagnostic Services
├── Session.py           # TCP Session Management for DoIP
└── utils.py             # Helper functions

Each protocol layer module follows the same pattern:
- Header class (dataclass) - Protocol header fields
- Packet/Frame/Message class (dataclass) - Header + Payload container
- Layer class - High-level API with send() and parse()

Session.py provides high-level TCP session management:
- Handles socket connection lifecycle
- Automatic DoIP message framing
- Context manager support for clean resource management
```

## Notes

### Implementation Details
- **IPv4**: Options not supported (IHL = 5 only), checksum auto-calculated
- **UDP**: Checksum always 0 (not computed per DoIP requirements)
- **Ethernet**: FCS (Frame Check Sequence) not generated or verified
- **DoIP**: Version validation via inverse check (version XOR inverse = 0xFF)
- **Errors**: All `parse()` methods raise `ValueError` for invalid data

### Standards Compliance
- **ISO 13400**: DoIP (Diagnostics over Internet Protocol)
- **ISO 14229**: UDS (Unified Diagnostic Services)
- **RFC 791**: IPv4
- **RFC 768**: UDP
- **IEEE 802.3**: Ethernet II

### Limitations
- No fragmentation support (IPv4 DF flag set)
- No IPv6 support
- No VLAN tagging
- No TCP support (UDP only for DoIP discovery)
- No DoIP authentication/encryption

## UI Integration

The library is designed for easy integration with GUI/CLI tools. It handles only byte manipulation - your UI manages the transport (sockets, raw sockets, etc.).

### GUI Backend API Guide

This section provides clear mapping between GUI actions and backend APIs for easy integration and maintenance.

#### 1. Scan for DoIP Devices (Scan Button)

**GUI Action:** User clicks "Scan" button

**Backend API:**
```python
import socket
import time
from fdoip import DoIPHeader

def scan_devices(timeout=10.0):
    """
    Scan network for DoIP devices.
    
    Returns:
        list: [(ip, vehicle_info_dict), ...]
        where vehicle_info_dict contains: vin, logical_addr, eid, gid
    """
    results = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(0.5)
        sock.bind(("", 13400))  # DoIP UDP port
        
        # Build Vehicle Identification Request (payload type 0x0001)
        vid_request = DoIPHeader(payload_type=0x0001).build(0)
        
        # Send broadcast
        sock.sendto(vid_request, ("255.255.255.255", 13400))
        
        # Listen for responses
        end_time = time.time() + timeout
        while time.time() < end_time:
            try:
                data, addr = sock.recvfrom(4096)
                header, payload = DoIPHeader.parse(data)
                
                if header.payload_type == 0x0004:  # Vehicle ID Response
                    ip = addr[0]
                    # Parse payload: VIN(17) + LogicalAddr(2) + EID(6) + GID(6) + ...
                    if len(payload) >= 32:
                        results[ip] = {
                            'vin': payload[0:17].decode('ascii', errors='ignore').strip('\x00'),
                            'logical_addr': int.from_bytes(payload[17:19], 'big'),
                            'eid': payload[19:25].hex().upper(),
                            'gid': payload[25:31].hex().upper(),
                        }
            except socket.timeout:
                continue
    finally:
        sock.close()
    
    return sorted(results.items())

# Usage in GUI
def on_scan_button_click():
    show_progress("Scanning...")
    devices = scan_devices(timeout=10.0)
    update_device_list(devices)  # Populate device listbox/table
```

#### 2. Connect to Device (Connect Button)

**GUI Action:** User selects device and clicks "Connect"

**Backend API:**
```python
from fdoip import DoIPSession

class DoIPController:
    """Controller class for managing DoIP connection"""
    
    def __init__(self):
        self.session = None
        self.connected = False
    
    def connect(self, host, source_address=0x0E00, target_address=0x1000):
        """
        Connect to DoIP device and activate routing.
        
        Args:
            host: Target IP address (from scan results)
            source_address: Tester logical address (default: 0x0E00)
            target_address: ECU logical address (default: 0x1000)
        
        Returns:
            bool: True if connected and activated, False otherwise
        
        Raises:
            ConnectionError: If connection fails
        """
        try:
            # Create session
            self.session = DoIPSession(
                host=host,
                port=13400,
                source_address=source_address,
                target_address=target_address,
                timeout=3.0
            )
            
            # Establish TCP connection
            self.session.connect()
            
            # Activate routing (required before sending diagnostics)
            if self.session.activate_routing():
                self.connected = True
                return True
            else:
                self.session.disconnect()
                raise ConnectionError("Routing activation failed")
                
        except Exception as e:
            self.connected = False
            if self.session:
                self.session.disconnect()
                self.session = None
            raise

# Usage in GUI
controller = DoIPController()

def on_connect_button_click():
    selected_ip = device_list.get_selected_ip()
    src_addr = int(source_addr_entry.get(), 16)  # e.g., "0x0E00"
    tgt_addr = int(target_addr_entry.get(), 16)  # e.g., "0x1000"
    
    try:
        if controller.connect(selected_ip, src_addr, tgt_addr):
            update_status("Connected")
            enable_send_button()
            enable_disconnect_button()
            disable_connect_button()
    except ConnectionError as e:
        show_error(f"Connection failed: {e}")
```

#### 3. Disconnect from Device (Disconnect Button)

**GUI Action:** User clicks "Disconnect"

**Backend API:**
```python
class DoIPController:
    def disconnect(self):
        """
        Disconnect from DoIP device (deactivate routing and close TCP).
        
        Returns:
            bool: True if disconnected successfully
        """
        if self.session and self.session.is_connected():
            try:
                # Send routing deactivation (optional but recommended)
                self.session.deactivate_routing()
            except:
                pass  # Ignore errors during deactivation
            
            # Close TCP connection
            self.session.disconnect()
            self.session = None
        
        self.connected = False
        return True

# Usage in GUI
def on_disconnect_button_click():
    controller.disconnect()
    update_status("Disconnected")
    disable_send_button()
    disable_disconnect_button()
    enable_connect_button()
```

#### 4. Send UDS Command (Send Button)

**GUI Action:** User enters UDS payload and clicks "Send"

**Backend API:**
```python
class DoIPController:
    def send_uds(self, uds_payload):
        """
        Send UDS diagnostic command.
        
        Args:
            uds_payload: UDS payload as bytes (e.g., bytes([0x22, 0xF1, 0x90]))
        
        Returns:
            dict: Response with keys: success, src_addr, tgt_addr, uds_data
                  or None on timeout
        
        Raises:
            ConnectionError: If not connected or connection lost
        """
        if not self.connected or not self.session:
            raise ConnectionError("Not connected")
        
        try:
            # Send UDS diagnostic message
            self.session.send_diagnostic(uds_payload)
            
            # Receive response (with timeout from session config)
            response = self.session.recv_diagnostic_response()
            
            if response:
                src_addr, tgt_addr, uds_data = response
                return {
                    'success': True,
                    'src_addr': src_addr,
                    'tgt_addr': tgt_addr,
                    'uds_data': uds_data,
                    'is_positive': uds_data[0] != 0x7F if uds_data else False
                }
            else:
                return None  # Timeout
                
        except OSError as e:
            # Connection lost
            self.connected = False
            raise ConnectionError(f"Send failed: {e}")

# Usage in GUI
def on_send_button_click():
    uds_hex = uds_entry.get_text()  # e.g., "22F190"
    
    try:
        uds_payload = bytes.fromhex(uds_hex)
    except ValueError:
        show_error("Invalid hex format")
        return
    
    try:
        show_status("Sending...")
        response = controller.send_uds(uds_payload)
        
        if response:
            display_response(response)
        else:
            show_warning("No response (timeout)")
            
    except ConnectionError as e:
        show_error(f"Error: {e}")
        on_disconnect_button_click()  # Auto-disconnect on error
```

#### 5. Parse and Display Response

**Backend API:**
```python
def parse_uds_response(uds_data):
    """
    Parse UDS response for display.
    
    Args:
        uds_data: Response bytes
    
    Returns:
        dict: Parsed response info
    """
    if not uds_data:
        return {'type': 'empty'}
    
    service_id = uds_data[0]
    
    # Negative response (0x7F + requested_sid + nrc)
    if service_id == 0x7F:
        if len(uds_data) >= 3:
            return {
                'type': 'negative',
                'requested_service': uds_data[1],
                'nrc': uds_data[2],
                'nrc_name': get_nrc_name(uds_data[2]),
                'raw': uds_data.hex().upper()
            }
    
    # Positive response
    return {
        'type': 'positive',
        'service_id': service_id,
        'data': uds_data[1:],
        'raw': uds_data.hex().upper()
    }

def get_nrc_name(nrc):
    """Get human-readable NRC name"""
    nrc_names = {
        0x10: "General Reject",
        0x11: "Service Not Supported",
        0x12: "Sub-Function Not Supported",
        0x13: "Incorrect Message Length",
        0x22: "Conditions Not Correct",
        0x31: "Request Out Of Range",
        0x33: "Security Access Denied",
        0x78: "Response Pending",
    }
    return nrc_names.get(nrc, f"Unknown (0x{nrc:02X})")

# Usage in GUI
def display_response(response):
    """Display response in GUI"""
    parsed = parse_uds_response(response['uds_data'])
    
    # Update response display
    response_text.clear()
    response_text.append(f"Source: 0x{response['src_addr']:04X}")
    response_text.append(f"Target: 0x{response['tgt_addr']:04X}")
    response_text.append(f"Raw: {parsed['raw']}")
    
    if parsed['type'] == 'negative':
        response_text.append(f"\n❌ Negative Response")
        response_text.append(f"   Service: 0x{parsed['requested_service']:02X}")
        response_text.append(f"   NRC: 0x{parsed['nrc']:02X} - {parsed['nrc_name']}")
    elif parsed['type'] == 'positive':
        response_text.append(f"\n✅ Positive Response")
        response_text.append(f"   Service: 0x{parsed['service_id']:02X}")
        response_text.append(f"   Data: {parsed['data'].hex().upper()}")
```

#### 6. Complete GUI Example

**Full integration example:**

```python
from fdoip import DoIPSession, DoIPHeader
import socket
import time

class DoIPGUI:
    """Complete GUI controller example"""
    
    def __init__(self):
        self.controller = DoIPController()
        self.devices = []
    
    # === Button Handlers ===
    
    def on_scan_clicked(self):
        """Scan button handler"""
        self.status_label.set_text("Scanning...")
        self.scan_button.set_enabled(False)
        
        # Run scan in background thread to avoid blocking UI
        def scan_thread():
            try:
                self.devices = scan_devices(timeout=10.0)
                # Update UI in main thread
                self.update_ui(lambda: self.populate_device_list(self.devices))
            finally:
                self.update_ui(lambda: self.scan_button.set_enabled(True))
        
        import threading
        threading.Thread(target=scan_thread, daemon=True).start()
    
    def on_connect_clicked(self):
        """Connect button handler"""
        selected = self.device_list.get_selected()
        if not selected:
            self.show_error("Please select a device")
            return
        
        ip = selected['ip']
        src = int(self.source_entry.get_text(), 16)
        tgt = int(self.target_entry.get_text(), 16)
        
        try:
            if self.controller.connect(ip, src, tgt):
                self.status_label.set_text(f"Connected to {ip}")
                self.connect_button.set_enabled(False)
                self.disconnect_button.set_enabled(True)
                self.send_button.set_enabled(True)
        except Exception as e:
            self.show_error(f"Connection failed: {e}")
    
    def on_disconnect_clicked(self):
        """Disconnect button handler"""
        self.controller.disconnect()
        self.status_label.set_text("Disconnected")
        self.connect_button.set_enabled(True)
        self.disconnect_button.set_enabled(False)
        self.send_button.set_enabled(False)
    
    def on_send_clicked(self):
        """Send button handler"""
        uds_hex = self.uds_entry.get_text()
        
        try:
            uds_payload = bytes.fromhex(uds_hex)
        except ValueError:
            self.show_error("Invalid hex format")
            return
        
        try:
            response = self.controller.send_uds(uds_payload)
            if response:
                self.display_response(response)
                self.add_to_history(uds_hex, response)
            else:
                self.show_warning("No response (timeout)")
        except ConnectionError as e:
            self.show_error(f"Send error: {e}")
            self.on_disconnect_clicked()
    
    # === Helper Methods ===
    
    def populate_device_list(self, devices):
        """Populate device list widget"""
        self.device_list.clear()
        for ip, info in devices:
            item = f"{ip} - VIN: {info['vin']} - LA: 0x{info['logical_addr']:04X}"
            self.device_list.add_item(ip, info, display=item)
        self.status_label.set_text(f"Found {len(devices)} device(s)")
    
    def display_response(self, response):
        """Display response in GUI"""
        parsed = parse_uds_response(response['uds_data'])
        
        text = f"Response from 0x{response['src_addr']:04X}:\n"
        text += f"Raw: {parsed['raw']}\n\n"
        
        if parsed['type'] == 'negative':
            text += f"❌ Negative Response\n"
            text += f"NRC: 0x{parsed['nrc']:02X} - {parsed['nrc_name']}"
        else:
            text += f"✅ Positive Response\n"
            text += f"Service: 0x{parsed['service_id']:02X}\n"
            text += f"Data: {parsed['data'].hex().upper()}"
        
        self.response_text.set_text(text)
    
    def add_to_history(self, request, response):
        """Add to command history"""
        timestamp = time.strftime("%H:%M:%S")
        parsed = parse_uds_response(response['uds_data'])
        status = "✅" if parsed['type'] == 'positive' else "❌"
        
        self.history_list.add_item(f"[{timestamp}] {status} {request} → {parsed['raw'][:20]}...")

# Initialize GUI
gui = DoIPGUI()
```

### Key Points for GUI Integration

1. **Thread Safety**: Run scan and send operations in background threads to avoid blocking UI
2. **Error Handling**: Always wrap API calls in try-except and show errors to user
3. **State Management**: Track connection state and enable/disable buttons accordingly
4. **Response Parsing**: Use helper functions to parse and display responses clearly
5. **Timeout Handling**: Handle None responses (timeouts) gracefully
6. **Auto-Disconnect**: Disconnect automatically on connection errors

### Quick Reference Table

| GUI Action | Backend API | Notes |
|------------|-------------|-------|
| Scan Devices | `scan_devices(timeout)` | UDP broadcast, returns list of (ip, info) |
| Connect | `session.connect()` + `session.activate_routing()` | Establish TCP + activate DoIP routing |
| Disconnect | `session.deactivate_routing()` + `session.disconnect()` | Deactivate routing + close TCP |
| Send UDS | `session.send_diagnostic(payload)` | Send diagnostic message |
| Receive Response | `session.recv_diagnostic_response()` | Returns (src, tgt, uds_data) or None |
| Check Connection | `session.is_connected()` | Returns bool |

### Send Workflow (Low-Level)
```python
# 1. Build the layer chain once
eth = EthernetLayer(src_mac, dst_mac)
ip = IPv4Layer(eth, src_ip, dst_ip)
udp = UDPLayer(ip, src_port, dst_port)
doip = DoIPLayer(udp)
uds = UDSLayer(doip)

# 2. Build frame bytes
uds_msg = UDSMessage(service_id=0x22, data=bytes.fromhex("F190"))
frame_bytes = uds.send(uds_msg)

# 3. Send via your transport layer
socket.send(frame_bytes)  # Your UI's socket/interface
```

### Receive Workflow
```python
# 1. Receive raw bytes
frame_bytes = socket.recv(4096)  # Your UI's socket/interface

# 2. Parse through all layers
uds_msg = uds.parse(frame_bytes)

# 3. Access data at any layer
print(f"UDS Service: 0x{uds_msg.service_id:02X}")
print(f"UDS Data: {uds_msg.data.hex()}")
print(f"Source IP: {bytes_to_ip(uds_msg.doip.udp.ip.header.src_ip)}")
print(f"Source MAC: {bytes_to_mac(uds_msg.doip.udp.ip.eth.header.src_mac)}")
```

### Error Handling
```python
try:
    uds_msg = uds.parse(frame_bytes)
except ValueError as e:
    print(f"Parse error: {e}")
    # Handle malformed packet
```

### Dynamic Configuration
```python
# Change destination on the fly
ip.dst_ip = ip_to_bytes("192.168.0.30")
new_frame = uds.send(uds_msg)

# Change DoIP payload type
frame = doip.send(payload, payload_type=0x8002)  # Routing activation
```
