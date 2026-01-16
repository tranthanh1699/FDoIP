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

### Quick Reference

| GUI Action | API | Parameters | Returns | Example |
|------------|-----|------------|---------|---------|
| **Scan** | `DoIPHeader.build()` + `DoIPHeader.parse()` | `payload_type=0x0001` | `(header, payload)` | UDP broadcast scan |
| **Connect** | `DoIPSession(host, ...)` | `host`, `source_address`, `target_address` | session object | Create & connect |
| **Activate** | `session.activate_routing()` | None | `bool` | Must call after connect |
| **Send UDS** | `session.send_diagnostic(data)` | `data: bytes` | `int` (bytes sent) | Send UDS command |
| **Receive** | `session.recv_diagnostic_response()` | None | `(src, tgt, data)` or `None` | Get response |
| **Disconnect** | `session.disconnect()` | None | None | Close connection |

---

### 1. Scan - Tìm DoIP Devices

**API:** `DoIPHeader`

**Input:**
```python
DoIPHeader(payload_type=0x0001)  # Vehicle ID Request
```

**Output:**
```python
# Parse response
header, payload = DoIPHeader.parse(received_data)
# header.payload_type == 0x0004  # Vehicle ID Response
# payload structure:
#   [0:17]   = VIN (17 bytes, ASCII)
#   [17:19]  = Logical Address (2 bytes, big-endian)
#   [19:25]  = EID (6 bytes)
#   [25:31]  = GID (6 bytes)
```

**Example:**
```python
import socket
from fdoip import DoIPHeader

# Tạo và gửi Vehicle ID Request
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
sock.bind(("", 13400))

request = DoIPHeader(payload_type=0x0001).build(0)
sock.sendto(request, ("255.255.255.255", 13400))

# Nhận response
data, addr = sock.recvfrom(4096)
header, payload = DoIPHeader.parse(data)

if header.payload_type == 0x0004:
    vin = payload[0:17].decode('ascii').strip('\x00')
    logical_addr = int.from_bytes(payload[17:19], 'big')
    print(f"Found device at {addr[0]}: VIN={vin}, LA=0x{logical_addr:04X}")
```

---

### 2. Connect - Kết nối TCP

**API:** `DoIPSession`

**Input:**
```python
DoIPSession(
    host="192.168.1.10",      # IP address từ scan
    port=13400,                # DoIP port (default)
    source_address=0x0E00,     # Tester logical address
    target_address=0x1000,     # ECU logical address
    timeout=3.0                # Timeout cho recv (seconds)
)
```

**Output:** DoIPSession object

**Example:**
```python
from fdoip import DoIPSession

# Tạo session
session = DoIPSession(
    host="192.168.1.10",
    source_address=0x0E00,
    target_address=0x1000
)

# Connect TCP
session.connect()

# Check connection
if session.is_connected():
    print("Connected!")
```

---

### 3. Activate Routing - Kích hoạt routing

**API:** `session.activate_routing()`

**Input:** None

**Output:** 
- `True` = routing activated successfully
- `False` = activation failed

**Example:**
```python
# Phải gọi sau connect(), trước send_diagnostic()
if session.activate_routing():
    print("Routing activated, ready to send UDS")
else:
    print("Routing activation failed")
    session.disconnect()
```

**⚠️ Important:** Bắt buộc phải activate routing trước khi gửi UDS commands!

---

### 4. Send UDS - Gửi lệnh chẩn đoán

**API:** `session.send_diagnostic(uds_payload)`

**Input:**
```python
uds_payload: bytes  # UDS command as bytes
# VD: bytes([0x22, 0xF1, 0x90])  # Read DID F190
# VD: bytes.fromhex("22F190")     # From hex string
```

**Output:**
```python
int  # Number of bytes sent
```

**Example:**
```python
# Gửi Read DID F190
uds_cmd = bytes.fromhex("22F190")
sent = session.send_diagnostic(uds_cmd)
print(f"Sent {sent} bytes")
```

---

### 5. Receive Response - Nhận response

**API:** `session.recv_diagnostic_response()`

**Input:** None (dùng timeout từ session config)

**Output:**
```python
# Success: tuple of (src_addr, tgt_addr, uds_data)
(0x1000, 0x0E00, b'\x62\xF1\x90...')

# Timeout: None
```

**Example:**
```python
# Gửi và nhận
session.send_diagnostic(bytes.fromhex("22F190"))
response = session.recv_diagnostic_response()

if response:
    src, tgt, data = response
    print(f"Response from 0x{src:04X}: {data.hex().upper()}")
    
    # Check positive/negative
    if data[0] == 0x7F:
        print(f"❌ Negative response, error code: 0x{data[2]:02X}")
    else:
        print(f"✅ Positive response, service: 0x{data[0]:02X}")
else:
    print("⚠ Timeout - no response")
```

---

### 6. Disconnect - Ngắt kết nối

**API:** `session.disconnect()` và `session.deactivate_routing()`

**Input:** None

**Output:** None

**Example:**
```python
# Optional: deactivate routing trước
try:
    session.deactivate_routing()
except:
    pass

# Close TCP connection
session.disconnect()
```

---

### Parse UDS Response

**Positive Response:**
```python
data = b'\x62\xF1\x90\x12\x34\x56\x78'
# [0] = 0x62 = Positive response to service 0x22
# [1:] = Data bytes
service_id = data[0]
response_data = data[1:]
```

**Negative Response:**
```python
data = b'\x7F\x22\x31'
# [0] = 0x7F = Negative response
# [1] = 0x22 = Requested service
# [2] = 0x31 = Error code (NRC)

if data[0] == 0x7F:
    requested_service = data[1]
    nrc = data[2]
    
    # Common NRC codes
    nrc_names = {
        0x10: "General Reject",
        0x11: "Service Not Supported",
        0x12: "Sub-Function Not Supported",
        0x13: "Incorrect Message Length",
        0x22: "Conditions Not Correct",
        0x31: "Request Out Of Range",
        0x33: "Security Access Denied",
        0x78: "Response Pending"
    }
```

---

### Complete Example

```python
from fdoip import DoIPSession, DoIPHeader
import socket

# 1. SCAN
def scan_devices():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("", 13400))
    sock.settimeout(0.5)
    
    request = DoIPHeader(payload_type=0x0001).build(0)
    sock.sendto(request, ("255.255.255.255", 13400))
    
    import time
    devices = {}
    end = time.time() + 10
    while time.time() < end:
        try:
            data, addr = sock.recvfrom(4096)
            header, payload = DoIPHeader.parse(data)
            if header.payload_type == 0x0004:
                devices[addr[0]] = {
                    'vin': payload[0:17].decode('ascii').strip('\x00'),
                    'logical_addr': int.from_bytes(payload[17:19], 'big')
                }
        except socket.timeout:
            continue
    sock.close()
    return devices

# 2. CONNECT
devices = scan_devices()
ip = list(devices.keys())[0]

session = DoIPSession(
    host=ip,
    source_address=0x0E00,
    target_address=0x1000,
    timeout=3.0
)

session.connect()

if not session.activate_routing():
    print("Routing failed!")
    session.disconnect()
    exit()

# 3. SEND UDS
uds_cmd = bytes.fromhex("22F190")  # Read DID F190
session.send_diagnostic(uds_cmd)

response = session.recv_diagnostic_response()
if response:
    src, tgt, data = response
    print(f"Response: {data.hex().upper()}")
    
    if data[0] == 0x7F:
        print(f"Negative response: NRC 0x{data[2]:02X}")
    else:
        print(f"Positive response: {data[1:].hex().upper()}")
else:
    print("Timeout")

# 4. DISCONNECT
session.deactivate_routing()
session.disconnect()
```

---

### Tips

- **Threading:** Chạy scan/send trong background thread để tránh freeze GUI
- **Timeout:** `recv_diagnostic_response()` trả về `None` = timeout (không phải exception)
- **Error Handling:** Wrap API calls trong `try-except`
- **Routing:** Luôn gọi `activate_routing()` sau `connect()` và trước `send_diagnostic()`

