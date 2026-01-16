# FDoIP - DoIP Library for Python

Python library implementing **DoIP (Diagnostics over IP)** and **UDS (Unified Diagnostic Services)** protocols for automotive ECU diagnostics.

**Protocol Stack**: Ethernet → IPv4 → UDP/TCP → DoIP → UDS  
**Standards**: ISO 13400 (DoIP), ISO 14229 (UDS)

---

## Installation

```bash
git clone <repository-url>
cd FDoIP
pip install -r requirements.txt
```

**Requirements**: Python 3.7+

---

## Quick Start

### 1. Scan for Devices

```python
from fdoip import scan_devices

# Simple scan with defaults
devices = scan_devices()

for ip, info in devices:
    print(f"{ip}: {info['vin']} (0x{info['logical_addr']:04X})")
```

### 2. Connect and Send UDS

```python
from fdoip import DoIPSession

# Create session
session = DoIPSession(
    host="192.168.1.10",
    source_address=0x0E00,
    target_address=0x1000
)

# Connect
session.connect()
session.activate_routing()

# Send UDS command (Read DID 0xF190)
session.send_diagnostic(bytes.fromhex("22F190"))

# Receive response
response = session.recv_diagnostic_response()
if response:
    src, tgt, data = response
    print(f"Response: {data.hex().upper()}")

# Disconnect
session.disconnect()
```

---

## API Reference for Frontend Integration

### Scanning API

#### `scan_devices()`

Discover all DoIP devices on the network.

**Parameters:**
- `timeout` (float, optional): Scan timeout in seconds - default `10.0`
- `broadcast_ip` (str, optional): Broadcast address - default `"255.255.255.255"`
- `port` (int, optional): UDP port - default `13400`

**Returns:**
```python
[(ip, info), ...]
# ip: str - IP address
# info: dict {
#   'vin': str,           # Vehicle Identification Number
#   'logical_addr': int,  # Logical address (0x1000, etc.)
#   'eid': str,           # Entity ID (MAC-like identifier)
#   'gid': str            # Group ID
# }
```

**Examples:**
```python
# Simple scan with default settings
devices = scan_devices()

# Custom timeout
devices = scan_devices(timeout=15.0)

# Specific network segment
devices = scan_devices(broadcast_ip="192.168.1.255", port=13400)
```

---

### Session API

#### `DoIPSession()`

Manages TCP connection to DoIP device.

**Constructor:**
```python
DoIPSession(
    host: str,                      # IP address (required)
    source_address: int = 0x0E00,   # Tester logical address
    target_address: int = 0x1000,   # ECU logical address
    port: int = 13400,              # DoIP TCP port
    timeout: float = 3.0            # Socket timeout in seconds
)
```

**Methods:**

| Method | Description | Returns |
|--------|-------------|---------|
| `connect()` | Establish TCP connection | None (raises on error) |
| `disconnect()` | Close connection | None |
| `is_connected()` | Check connection status | `bool` |
| `activate_routing()` | Activate DoIP routing | `bool` (True = success) |
| `deactivate_routing()` | Deactivate routing | `bool` |
| `send_diagnostic(bytes)` | Send UDS command | `int` (bytes sent) |
| `recv_diagnostic_response()` | Receive UDS response | `(src, tgt, data)` or `None` |

**Example:**
```python
session = DoIPSession(host="192.168.1.10")

try:
    session.connect()
    
    if session.activate_routing():
        # Send UDS command
        session.send_diagnostic(bytes.fromhex("1001"))
        
        # Receive response
        response = session.recv_diagnostic_response()
        if response:
            src, tgt, data = response
            print(data.hex())
    
finally:
    session.disconnect()
```

---

### UDS Response Parsing

#### Positive Response
```python
data = b'\x62\xF1\x90ABCD1234567'
# [0] = 0x62 = Response to service 0x22
# [1:] = Data payload

service_id = data[0]
response_data = data[1:]
```

#### Negative Response
```python
data = b'\x7F\x22\x31'
# [0] = 0x7F = Negative response indicator
# [1] = 0x22 = Requested service
# [2] = 0x31 = NRC (Negative Response Code)

if data[0] == 0x7F:
    requested_service = data[1]
    nrc = data[2]
```

#### Common NRC Codes
| Code | Name |
|------|------|
| `0x10` | General Reject |
| `0x11` | Service Not Supported |
| `0x12` | Sub-Function Not Supported |
| `0x13` | Incorrect Message Length |
| `0x22` | Conditions Not Correct |
| `0x31` | Request Out Of Range |
| `0x33` | Security Access Denied |
| `0x78` | Response Pending |

**Helper Function:**
```python
def parse_response(data):
    """Parse UDS response and return human-readable status."""
    if not data:
        return "Empty response"
    
    if data[0] == 0x7F and len(data) >= 3:
        nrc_map = {
            0x10: "General Reject",
            0x11: "Service Not Supported",
            0x22: "Conditions Not Correct",
            0x31: "Request Out Of Range",
            0x33: "Security Access Denied"
        }
        nrc = data[2]
        return f"Negative: {nrc_map.get(nrc, f'0x{nrc:02X}')}"
    else:
        return f"Positive: Service 0x{data[0]:02X}"

# Usage
response = session.recv_diagnostic_response()
if response:
    _, _, data = response
    print(parse_response(data))
```

---

### Constants

Access protocol constants for configuration:

```python
from fdoip import constants

# Ports
constants.DOIP_UDP_PORT         # 13400
constants.DOIP_TCP_PORT         # 13400

# Timeouts
constants.DEFAULT_SCAN_TIMEOUT  # 10.0 seconds
constants.DEFAULT_TCP_TIMEOUT   # 3.0 seconds

# Network
constants.DEFAULT_BROADCAST_ADDRESS  # "255.255.255.255"

# DoIP Payload Types
constants.DOIP_VEHICLE_IDENTIFICATION_REQUEST   # 0x0001
constants.DOIP_ROUTING_ACTIVATION_REQUEST       # 0x0005
constants.DOIP_DIAGNOSTIC_MESSAGE               # 0x8001

# NRC Codes
constants.NRC_SERVICE_NOT_SUPPORTED      # 0x11
constants.NRC_CONDITIONS_NOT_CORRECT     # 0x22
constants.NRC_SECURITY_ACCESS_DENIED     # 0x33
```

---

## Complete Example

```python
from fdoip import scan_devices, DoIPSession

# 1. Scan for devices
print("Scanning network...")
devices = scan_devices()

if not devices:
    print("No devices found")
    exit()

# 2. Select first device
ip, info = devices[0]
print(f"Selected: {ip} - VIN: {info['vin']}")

# 3. Create session
session = DoIPSession(
    host=ip,
    source_address=0x0E00,
    target_address=0x1000
)

# 4. Connect
session.connect()
print("Connected successfully")

# 5. Activate routing
if not session.activate_routing():
    print("Routing activation failed")
    session.disconnect()
    exit()

print("Routing activated")

# 6. Send UDS command - Read VIN (DID 0xF190)
session.send_diagnostic(bytes.fromhex("22F190"))
print("Sent: 22F190")

# 7. Receive response
response = session.recv_diagnostic_response()

if response:
    src, tgt, data = response
    print(f"Response: {data.hex().upper()}")
    
    if data[0] == 0x7F:
        print(f"Error: NRC 0x{data[2]:02X}")
    else:
        vin = data[3:].decode('ascii', errors='ignore')
        print(f"VIN: {vin}")
else:
    print("Response timeout")

# 8. Disconnect
session.deactivate_routing()
session.disconnect()
print("Disconnected")
```

---

## CLI Tool

### Interactive Mode (Default)

```bash
python main.py
# or
python main.py interactive
```

**Workflow:**
1. Scan for devices on network
2. Select device by index
3. Configure source/target addresses
4. Connect and activate routing
5. Send multiple UDS commands
6. Type 'q' to quit or 'd' to disconnect

### Scan Mode

```bash
python main.py scan
python main.py scan --timeout 15.0 --broadcast 192.168.1.255
```

### Connect Mode

```bash
python main.py connect 192.168.1.10 --uds 22F190
python main.py connect 192.168.1.10 --source 0x0E00 --target 0x1000 --uds 1001
```

**Options:**
- `--broadcast`: Broadcast IP for scanning
- `--timeout`: Operation timeout in seconds
- `--source`: Source logical address (hex)
- `--target`: Target logical address (hex)
- `--uds`: UDS payload in hex format
- `--port`: DoIP port (default: 13400)

---

## Architecture

### Module Structure

```
fdoip/
├── __init__.py       # Public API exports
├── constants.py      # Protocol constants
├── Scanner.py        # Device discovery
├── Session.py        # TCP session management
├── DoIP.py           # DoIP protocol layer
├── UDS.py            # UDS protocol layer
├── UDP.py            # UDP transport layer
├── IPv4.py           # IPv4 network layer
├── Ethernet.py       # Ethernet data link layer
└── utils.py          # Helper functions
```

### Layer Stack

```
Application:  UDS Layer → DoIP Layer
Transport:    TCP/UDP Layer
Network:      IPv4 Layer
Data Link:    Ethernet Layer
```

---

## Best Practices

### Error Handling

```python
try:
    session.connect()
    session.activate_routing()
    session.send_diagnostic(data)
    response = session.recv_diagnostic_response()
except ConnectionError as e:
    print(f"Connection failed: {e}")
except OSError as e:
    print(f"Network error: {e}")
finally:
    session.disconnect()
```

### Session Management

```python
# Option 1: Context manager (automatic cleanup)
with DoIPSession(host=ip) as session:
    session.connect()
    session.activate_routing()
    # ... work with session ...
    # Automatically disconnects on exit

# Option 2: Manual management
session = DoIPSession(host=ip)
try:
    session.connect()
    # ... work with session ...
finally:
    session.disconnect()
```

### Timeout Configuration

```python
# Increase timeout for slow ECUs
session = DoIPSession(host=ip, timeout=5.0)

# Check for timeout on receive
response = session.recv_diagnostic_response()
if response is None:
    print("ECU not responding - timeout occurred")
```

### Connection Monitoring

```python
# Check connection status before sending
if session.is_connected():
    session.send_diagnostic(data)
else:
    print("Session disconnected, reconnecting...")
    session.connect()
    session.activate_routing()
```

---

## FAQ

**Q: How to check if device is still connected?**  
A: Use `session.is_connected()` - returns `True`/`False`

**Q: What does recv_diagnostic_response() return on timeout?**  
A: Returns `None` when timeout occurs (not an exception)

**Q: Do I need to send keep-alive messages?**  
A: No - TCP connection automatically maintains session

**Q: How to parse negative responses?**  
A: Check if `data[0] == 0x7F`, NRC code is at `data[2]`

**Q: Can I send multiple UDS commands consecutively?**  
A: Yes - after `activate_routing()`, you can send/receive multiple times

**Q: How to handle connection loss?**  
A: Catch `ConnectionError` or `OSError`, then reconnect if needed

**Q: What's the default timeout?**  
A: 3.0 seconds for TCP operations, 10.0 seconds for scanning

---

## GUI Integration Guide

This section provides detailed specifications for integrating FDoIP library into GUI applications. All teams implementing GUI should follow this standard workflow and API contract.

### Application Workflow

The typical GUI application workflow consists of three main phases:

```
Phase 1: Device Discovery
    ↓
Phase 2: Connection Establishment  
    ↓
Phase 3: Diagnostic Communication
```

---

### Phase 1: Device Discovery

**Purpose**: Scan network to discover available DoIP devices and populate device selection list in GUI.

#### API: `scan_devices()`

**Function Signature**:
```python
def scan_devices(
    timeout: float = 10.0,
    broadcast_ip: str = "255.255.255.255", 
    port: int = 13400
) -> List[Tuple[str, Dict]]
```

**Input Parameters**:
| Parameter | Type | Default | Description | Validation |
|-----------|------|---------|-------------|------------|
| `timeout` | float | 10.0 | Scan timeout in seconds | Must be > 0 |
| `broadcast_ip` | str | "255.255.255.255" | Broadcast address | Valid IP format |
| `port` | int | 13400 | UDP discovery port | 1-65535 |

**Return Value**:
```python
# Returns list of tuples: [(ip, info), ...]
List[Tuple[str, Dict]]

# Each info dict contains:
{
    'vin': str,           # Vehicle Identification Number (17 chars)
    'logical_addr': int,  # ECU logical address (e.g., 0x1000)
    'eid': str,           # Entity ID in hex format (e.g., "001122AABBCC")
    'gid': str            # Group ID in hex format (e.g., "FFFFFFFFFFFF")
}
```

**Return Scenarios**:
- **Success with devices**: Returns non-empty list of (ip, info) tuples
- **No devices found**: Returns empty list `[]` (NOT None, no exception)
- **Network error**: Raises `OSError` with error details

**Example Return**:
```python
[
    ("192.168.1.10", {
        'vin': 'WBA12345678901234',
        'logical_addr': 4096,  # 0x1000
        'eid': '001122AABBCC',
        'gid': 'FFFFFFFFFFFF'
    }),
    ("192.168.1.20", {
        'vin': 'WVW98765432109876',
        'logical_addr': 4352,  # 0x1100
        'eid': 'FFEEDDCCBBAA',
        'gid': 'FFFFFFFFFFFF'
    })
]
```

**GUI Implementation Requirements**:
1. **Run in background thread** - blocking operation, typically takes full timeout duration
2. **Show progress indicator** - inform user of scan progress
3. **Handle empty results** - display "No devices found" message
4. **Display device info** - show VIN, IP, logical address in selectable list
5. **Allow rescan** - provide button to trigger new scan

**Error Handling**:
```python
try:
    devices = scan_devices(timeout=10.0)
    if not devices:
        # No devices found - not an error condition
        show_message("No DoIP devices found on network")
    else:
        # Populate device list in GUI
        for ip, info in devices:
            add_device_to_list(ip, info['vin'], info['logical_addr'])
except OSError as e:
    # Network error - firewall, permissions, etc.
    show_error(f"Network error: {e}")
```

**Threading Example**:
```python
from threading import Thread

def on_scan_button_click():
    show_progress("Scanning network...")
    thread = Thread(target=perform_scan)
    thread.daemon = True
    thread.start()

def perform_scan():
    try:
        devices = scan_devices(timeout=10.0)
        gui_thread_callback(lambda: update_device_list(devices))
    except OSError as e:
        gui_thread_callback(lambda: show_error(str(e)))
    finally:
        gui_thread_callback(hide_progress)
```

---

### Phase 2: Connection Establishment

**Purpose**: Establish TCP connection to selected device and activate DoIP routing.

#### Workflow Sequence:
```
1. Create DoIPSession instance
2. Call connect() - establishes TCP connection
3. Call activate_routing() - activates DoIP routing layer
4. Ready for diagnostic communication
```

#### API: `DoIPSession` Class

**Constructor**:
```python
def __init__(
    self,
    host: str,                      # Required
    source_address: int = 0x0E00,   # Optional, default tester address
    target_address: int = 0x1000,   # Optional, default ECU address
    port: int = 13400,              # Optional, default DoIP port
    timeout: float = 3.0            # Optional, socket timeout
)
```

**Constructor Parameters**:
| Parameter | Type | Required | Default | Description | Validation |
|-----------|------|----------|---------|-------------|------------|
| `host` | str | Yes | - | Target device IP address | Valid IP format |
| `source_address` | int | No | 0x0E00 | Tester logical address | 0x0000-0xFFFF |
| `target_address` | int | No | 0x1000 | ECU logical address | 0x0000-0xFFFF |
| `port` | int | No | 13400 | DoIP TCP port | 1-65535 |
| `timeout` | float | No | 3.0 | Socket timeout in seconds | Must be > 0 |

**Common Address Values**:
- Tester (source): `0x0E00` (physical), `0x0E80` (functional)
- ECU Gateway: `0x1000`
- ECU Engine: `0x1100`
- ECU Transmission: `0x1200`
- ECU ABS/ESP: `0x1300`

#### Method: `connect()`

**Purpose**: Establish TCP connection to DoIP device.

**Signature**:
```python
def connect() -> bool
```

**Returns**: 
- `True` - Connection established successfully
- Raises `ConnectionError` on failure

**Possible Exceptions**:
| Exception | Cause | Recommended Action |
|-----------|-------|-------------------|
| `ConnectionError` | Cannot connect to host | Check IP, network connectivity |
| `socket.timeout` | Connection timeout | Increase timeout or check device |
| `OSError` | Network/socket error | Check firewall, network settings |

**State Changes**:
- Before: Session is disconnected
- After: TCP connection established, session is connected

#### Method: `activate_routing()`

**Purpose**: Activate DoIP routing layer to enable diagnostic communication.

**Signature**:
```python
def activate_routing(activation_type: int = 0x00) -> bool
```

**Parameters**:
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `activation_type` | int | 0x00 | 0x00=Default, 0x01=WWH-OBD, 0xE0=Central Security |

**Returns**:
- `True` - Routing activated successfully (response code 0x10)
- `False` - Routing activation failed (incorrect response or NACK)

**Return Value Meanings**:
- `True`: ECU accepted routing activation, ready for diagnostics
- `False`: ECU rejected activation (wrong source address, unsupported type, etc.)

**State Changes**:
- Before: Connected but routing not active
- After: Routing active, can send/receive diagnostic messages

**Error Handling**:
```python
session = DoIPSession(host="192.168.1.10")

try:
    # Step 1: Connect
    session.connect()  # May raise ConnectionError
    
    # Step 2: Activate routing
    if not session.activate_routing():
        # Routing activation failed - ECU rejected
        session.disconnect()
        show_error("ECU rejected routing activation - check addresses")
        return
    
    # Success - ready for diagnostics
    update_connection_status("Connected")
    enable_diagnostic_controls()
    
except ConnectionError as e:
    show_error(f"Connection failed: {e}")
except OSError as e:
    show_error(f"Network error: {e}")
```

#### Method: `disconnect()`

**Purpose**: Close TCP connection and clean up resources.

**Signature**:
```python
def disconnect() -> None
```

**Returns**: None

**Behavior**:
- Closes TCP socket
- Resets connection state
- Safe to call multiple times
- Safe to call if already disconnected

**State Changes**:
- Before: May be connected or disconnected
- After: Guaranteed disconnected, resources released

**Usage**:
```python
# Always disconnect in finally block
try:
    session.connect()
    # ... diagnostic operations ...
finally:
    session.disconnect()  # Ensures cleanup
```

#### Method: `is_connected()`

**Purpose**: Check current connection state.

**Signature**:
```python
def is_connected() -> bool
```

**Returns**:
- `True` - Session has active TCP connection
- `False` - Session is disconnected

**Use Cases**:
- Before sending commands: verify connection still active
- Periodic connection monitoring in GUI
- Enable/disable GUI controls based on state

---

### Phase 3: Diagnostic Communication

**Purpose**: Send UDS diagnostic commands and receive responses.

#### Workflow Sequence:
```
1. Prepare UDS command (hex string → bytes)
2. Call send_diagnostic(bytes) - sends command to ECU
3. Call recv_diagnostic_response() - waits for response
4. Parse response data
5. Display result to user
```

#### Method: `send_diagnostic()`

**Purpose**: Send UDS diagnostic message to ECU.

**Signature**:
```python
def send_diagnostic(
    uds_payload: bytes,
    src_addr: Optional[int] = None,
    tgt_addr: Optional[int] = None
) -> int
```

**Parameters**:
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `uds_payload` | bytes | Yes | UDS service data (raw bytes) |
| `src_addr` | int | No | Override source address (uses constructor value if None) |
| `tgt_addr` | int | No | Override target address (uses constructor value if None) |

**Returns**: Number of bytes sent (for logging/debugging)

**Raises**:
- `ConnectionError` - If not connected (call `connect()` first)
- `OSError` - On send failure (connection lost, network error)

**Input Validation**:
- `uds_payload` must not be empty
- `uds_payload` typically starts with service ID (0x10, 0x22, 0x27, etc.)
- Maximum payload length: depends on ECU (typically 4095 bytes for DoIP)

**Example Commands**:
```python
# Read Data By Identifier (service 0x22) - DID 0xF190 (VIN)
session.send_diagnostic(bytes.fromhex("22F190"))

# Diagnostic Session Control (service 0x10) - Extended session
session.send_diagnostic(bytes.fromhex("1003"))

# Security Access (service 0x27) - Request seed
session.send_diagnostic(bytes.fromhex("2701"))

# Tester Present (service 0x3E)
session.send_diagnostic(bytes.fromhex("3E00"))
```

#### Method: `recv_diagnostic_response()`

**Purpose**: Receive UDS diagnostic response from ECU.

**Signature**:
```python
def recv_diagnostic_response() -> Optional[Tuple[int, int, bytes]]
```

**Returns**:
```python
# Success: Returns tuple of (source_address, target_address, data)
(int, int, bytes)

# Timeout: Returns None
None
```

**Return Value Structure**:
| Element | Type | Description |
|---------|------|-------------|
| `source_address` | int | ECU logical address (who sent response) |
| `target_address` | int | Tester logical address (who receives response) |
| `data` | bytes | UDS response payload (raw bytes) |

**Return Scenarios**:
| Scenario | Return Value | Meaning |
|----------|--------------|---------|
| Positive response received | `(src, tgt, data)` | ECU responded successfully |
| Negative response received | `(src, tgt, data)` | ECU sent error (data[0] == 0x7F) |
| Timeout (no response) | `None` | ECU did not respond within timeout |
| Connection lost | Raises `OSError` | Network error during receive |

**Important**: 
- Timeout returns `None`, **NOT an exception**
- Must check for `None` before unpacking tuple
- Timeout duration is set in constructor (default 3.0 seconds)

**Response Data Format**:

**Positive Response**:
```python
data = b'\x62\xF1\x90WBADT12345678901'
# [0]    = 0x62 = Positive response to service 0x22
# [1]    = 0xF1 = DID high byte
# [2]    = 0x90 = DID low byte
# [3:]   = Data payload (VIN in this case)
```

**Negative Response**:
```python
data = b'\x7F\x22\x31'
# [0] = 0x7F = Negative response indicator
# [1] = 0x22 = Requested service ID
# [2] = 0x31 = NRC (Negative Response Code)
```

**Complete Send/Receive Example**:
```python
# Send command
session.send_diagnostic(bytes.fromhex("22F190"))

# Receive response
response = session.recv_diagnostic_response()

if response is None:
    # Timeout - ECU did not respond
    show_error("Timeout: ECU not responding")
else:
    # Response received
    src_addr, tgt_addr, data = response
    
    if data[0] == 0x7F:
        # Negative response
        requested_service = data[1]
        nrc = data[2]
        show_error(f"Negative response: NRC 0x{nrc:02X}")
    else:
        # Positive response
        service_response = data[0]  # e.g., 0x62 for service 0x22
        payload = data[1:]
        show_success(f"Response: {payload.hex()}")
```

---

### Response Parsing Specification

#### Identifying Response Type

**Check byte [0] of response data**:
```python
if data[0] == 0x7F:
    # Negative response
else:
    # Positive response
```

#### Positive Response Structure

| Byte | Description | Example |
|------|-------------|---------|
| [0] | Service ID + 0x40 | 0x22 → 0x62 |
| [1:] | Service-specific data | Response payload |

**Examples**:
```python
# Service 0x22 (Read Data By Identifier)
Request:  22 F1 90
Response: 62 F1 90 <17 bytes VIN data>

# Service 0x10 (Session Control)
Request:  10 03
Response: 50 03 <session parameters>

# Service 0x27 (Security Access - Request Seed)
Request:  27 01
Response: 67 01 <4 bytes seed>
```

#### Negative Response Structure

| Byte | Description | Example |
|------|-------------|---------|
| [0] | 0x7F | Always 0x7F |
| [1] | Requested service ID | 0x22 |
| [2] | NRC (error code) | 0x31 |

**Common NRC Codes**:
| Code | Name | Meaning | Recommended Action |
|------|------|---------|-------------------|
| 0x10 | General Reject | Generic error | Check request format |
| 0x11 | Service Not Supported | Service not available | Use different service |
| 0x12 | Sub-Function Not Supported | Sub-function invalid | Check sub-function value |
| 0x13 | Incorrect Message Length | Wrong data length | Verify request length |
| 0x22 | Conditions Not Correct | Preconditions not met | Change session or state |
| 0x31 | Request Out Of Range | Parameter out of range | Check parameter values |
| 0x33 | Security Access Denied | Security not unlocked | Perform security access |
| 0x35 | Invalid Key | Wrong security key | Use correct key |
| 0x78 | Response Pending | Processing, wait | Send again or wait |

**Parsing Negative Response**:
```python
if data[0] == 0x7F and len(data) >= 3:
    requested_service = data[1]
    nrc = data[2]
    
    nrc_descriptions = {
        0x11: "Service Not Supported",
        0x22: "Conditions Not Correct",
        0x31: "Request Out Of Range",
        0x33: "Security Access Denied",
        0x78: "Response Pending"
    }
    
    error_msg = nrc_descriptions.get(nrc, f"Unknown NRC 0x{nrc:02X}")
    show_error(f"ECU Error: {error_msg}")
```

---

### Complete GUI Integration Example

**Recommended Application Structure**:

```python
from fdoip import scan_devices, DoIPSession
from threading import Thread

class DoIPController:
    """Main controller for DoIP operations in GUI application"""
    
    def __init__(self):
        self.session = None
        self.connected = False
        self.current_device = None
    
    # Phase 1: Device Discovery
    def discover_devices_async(self, callback):
        """
        Scan for devices in background thread
        
        Args:
            callback: Function to call with results: callback(devices, error)
        """
        def worker():
            try:
                devices = scan_devices(timeout=10.0)
                callback(devices, None)
            except OSError as e:
                callback(None, str(e))
        
        thread = Thread(target=worker)
        thread.daemon = True
        thread.start()
    
    # Phase 2: Connection
    def connect_to_device(self, ip, source_addr=0x0E00, target_addr=0x1000):
        """
        Connect to selected device
        
        Args:
            ip: Device IP address
            source_addr: Tester logical address
            target_addr: ECU logical address
        
        Returns:
            dict: {'success': bool, 'message': str}
        """
        try:
            # Create session
            self.session = DoIPSession(
                host=ip,
                source_address=source_addr,
                target_address=target_addr,
                timeout=3.0
            )
            
            # Establish TCP connection
            self.session.connect()
            
            # Activate routing
            if not self.session.activate_routing():
                self.session.disconnect()
                return {
                    'success': False,
                    'message': 'Routing activation failed - ECU rejected connection'
                }
            
            self.connected = True
            self.current_device = ip
            
            return {
                'success': True,
                'message': f'Connected to {ip}'
            }
            
        except ConnectionError as e:
            return {
                'success': False,
                'message': f'Connection failed: {e}'
            }
        except OSError as e:
            return {
                'success': False,
                'message': f'Network error: {e}'
            }
    
    def disconnect(self):
        """
        Disconnect from current device
        
        Returns:
            dict: {'success': bool, 'message': str}
        """
        if self.session:
            try:
                if self.connected:
                    self.session.deactivate_routing()
            except:
                pass
            
            self.session.disconnect()
            self.session = None
            self.connected = False
            
            return {
                'success': True,
                'message': 'Disconnected'
            }
        
        return {
            'success': True,
            'message': 'Already disconnected'
        }
    
    # Phase 3: Diagnostic Communication
    def send_uds_command(self, hex_string):
        """
        Send UDS command and receive response
        
        Args:
            hex_string: UDS command in hex format (e.g., "22F190")
        
        Returns:
            dict with keys:
                - success: bool
                - type: 'positive' | 'negative' | 'timeout' | 'error'
                - data: str (hex format of response)
                - message: str (human-readable description)
                - service_id: int (for positive response)
                - nrc: int (for negative response)
                - raw_bytes: bytes (raw response data)
        """
        if not self.connected or not self.session:
            return {
                'success': False,
                'type': 'error',
                'message': 'Not connected to device'
            }
        
        try:
            # Convert hex string to bytes
            uds_bytes = bytes.fromhex(hex_string.replace(" ", ""))
            
            # Send command
            self.session.send_diagnostic(uds_bytes)
            
            # Receive response
            response = self.session.recv_diagnostic_response()
            
            # Handle timeout
            if response is None:
                return {
                    'success': False,
                    'type': 'timeout',
                    'message': 'Timeout: ECU did not respond within timeout period',
                    'data': None
                }
            
            # Unpack response
            src_addr, tgt_addr, data = response
            
            # Check if negative response
            if data[0] == 0x7F and len(data) >= 3:
                nrc = data[2]
                return {
                    'success': False,
                    'type': 'negative',
                    'data': data.hex().upper(),
                    'raw_bytes': data,
                    'nrc': nrc,
                    'requested_service': data[1],
                    'message': self._get_nrc_description(nrc)
                }
            
            # Positive response
            return {
                'success': True,
                'type': 'positive',
                'data': data.hex().upper(),
                'raw_bytes': data,
                'service_id': data[0],
                'payload': data[1:],
                'message': f'Positive response from service 0x{data[0]:02X}'
            }
            
        except ConnectionError as e:
            self.connected = False
            return {
                'success': False,
                'type': 'error',
                'message': f'Connection error: {e}'
            }
        except ValueError as e:
            return {
                'success': False,
                'type': 'error',
                'message': f'Invalid hex format: {e}'
            }
        except Exception as e:
            return {
                'success': False,
                'type': 'error',
                'message': f'Unexpected error: {e}'
            }
    
    @staticmethod
    def _get_nrc_description(nrc):
        """Get human-readable description of NRC code"""
        nrc_map = {
            0x10: "General Reject",
            0x11: "Service Not Supported",
            0x12: "Sub-Function Not Supported",
            0x13: "Incorrect Message Length",
            0x22: "Conditions Not Correct",
            0x31: "Request Out Of Range",
            0x33: "Security Access Denied",
            0x35: "Invalid Key",
            0x78: "Response Pending"
        }
        return nrc_map.get(nrc, f"Unknown NRC: 0x{nrc:02X}")
    
    def is_connected(self):
        """Check connection status"""
        return self.connected and self.session and self.session.is_connected()


# GUI Usage Example
controller = DoIPController()

# Step 1: Scan devices
def on_scan_complete(devices, error):
    if error:
        show_error(f"Scan failed: {error}")
    elif not devices:
        show_info("No devices found")
    else:
        populate_device_list(devices)

controller.discover_devices_async(on_scan_complete)

# Step 2: Connect
result = controller.connect_to_device("192.168.1.10", 0x0E00, 0x1000)
if result['success']:
    show_success(result['message'])
else:
    show_error(result['message'])

# Step 3: Send UDS commands
result = controller.send_uds_command("22F190")
if result['success']:
    print(f"✓ Response: {result['data']}")
    print(f"  Message: {result['message']}")
else:
    print(f"✗ Failed: {result['message']}")
    if result['type'] == 'negative':
        print(f"  NRC: 0x{result['nrc']:02X}")

# Step 4: Disconnect
controller.disconnect()
```

---

### Threading and Concurrency Guidelines

**Critical Rules**:
1. **All network operations must run in background threads**
2. **GUI updates must happen on main thread**
3. **Use callbacks or signals to communicate between threads**

**Blocking Operations** (must use threads):
- `scan_devices()` - blocks for full timeout period (10s default)
- `session.connect()` - blocks until connection established or timeout
- `session.send_diagnostic()` + `recv_diagnostic_response()` - blocks until response or timeout

**Thread-Safe Pattern**:
```python
import threading
from queue import Queue

class ThreadSafeController:
    def __init__(self):
        self.result_queue = Queue()
    
    def operation_async(self, callback):
        """Run operation in background, callback on main thread"""
        def worker():
            try:
                result = blocking_operation()
                self.result_queue.put(('success', result))
            except Exception as e:
                self.result_queue.put(('error', str(e)))
            
            # Schedule callback on main thread
            schedule_on_main_thread(lambda: self._handle_result(callback))
        
        thread = threading.Thread(target=worker)
        thread.daemon = True
        thread.start()
    
    def _handle_result(self, callback):
        """Process result on main thread"""
        if not self.result_queue.empty():
            status, data = self.result_queue.get()
            callback(status, data)
```

---

### API Error Handling Matrix

| API Method | Success Return | Error Behavior | Exception Types |
|------------|---------------|----------------|-----------------|
| `scan_devices()` | `List[(ip, info)]` | Empty list `[]` on no devices | `OSError` on network error |
| `session.connect()` | `True` | Raises exception | `ConnectionError`, `OSError` |
| `session.activate_routing()` | `True`/`False` | `False` on ECU reject | `ConnectionError` if not connected |
| `session.send_diagnostic()` | `int` (bytes sent) | Raises exception | `ConnectionError`, `OSError` |
| `session.recv_diagnostic_response()` | `(src, tgt, data)` or `None` | `None` on timeout | `ConnectionError`, `OSError` |
| `session.disconnect()` | `None` | Never raises | None |
| `session.is_connected()` | `True`/`False` | Never raises | None |

**Exception Handling Strategy**:
```python
try:
    # Network operations
    devices = scan_devices()
    session.connect()
    session.activate_routing()
    session.send_diagnostic(data)
    
except ConnectionError as e:
    # Connection-specific errors (wrong IP, refused, etc.)
    log_error(f"Connection error: {e}")
    show_user_error("Cannot connect to device")
    
except OSError as e:
    # Generic network errors (firewall, network down, etc.)
    log_error(f"Network error: {e}")
    show_user_error("Network problem - check connection")
    
except ValueError as e:
    # Input validation errors (invalid hex, etc.)
    log_error(f"Invalid input: {e}")
    show_user_error("Invalid command format")
    
except Exception as e:
    # Unexpected errors
    log_error(f"Unexpected error: {e}")
    show_user_error("Unexpected error occurred")
    
finally:
    # Always cleanup
    if session:
        session.disconnect()
```

---

### State Machine for GUI Applications

**Connection States**:
```
DISCONNECTED → CONNECTING → CONNECTED → DISCONNECTING → DISCONNECTED
     ↑                                                         |
     └─────────────────────────────────────────────────────────┘
```

**State Definitions**:
| State | Description | Allowed Operations | GUI Controls State |
|-------|-------------|-------------------|-------------------|
| DISCONNECTED | No active connection | `scan_devices()`, `connect()` | Enable: Scan, Connect<br>Disable: Send, Disconnect |
| CONNECTING | Connection in progress | None (wait) | Disable: All buttons<br>Show: Progress indicator |
| CONNECTED | Active session | `send_diagnostic()`, `disconnect()` | Enable: Send, Disconnect<br>Disable: Scan, Connect |
| DISCONNECTING | Disconnection in progress | None (wait) | Disable: All buttons |

**State Transition Example**:
```python
class ConnectionStateMachine:
    DISCONNECTED = 0
    CONNECTING = 1
    CONNECTED = 2
    DISCONNECTING = 3
    
    def __init__(self):
        self.state = self.DISCONNECTED
        self.controller = DoIPController()
    
    def connect(self, ip):
        if self.state != self.DISCONNECTED:
            return {'success': False, 'message': 'Invalid state'}
        
        self.state = self.CONNECTING
        update_gui_state(self.state)
        
        result = self.controller.connect_to_device(ip)
        
        if result['success']:
            self.state = self.CONNECTED
        else:
            self.state = self.DISCONNECTED
        
        update_gui_state(self.state)
        return result
    
    def disconnect(self):
        if self.state != self.CONNECTED:
            return {'success': False, 'message': 'Not connected'}
        
        self.state = self.DISCONNECTING
        update_gui_state(self.state)
        
        result = self.controller.disconnect()
        self.state = self.DISCONNECTED
        update_gui_state(self.state)
        
        return result
```

---

### Common UDS Commands Reference

For GUI quick-access buttons or dropdown menus:

| Command | Service | Description | Request | Response Format |
|---------|---------|-------------|---------|----------------|
| Read VIN | 0x22 | Read vehicle identification | `22 F1 90` | `62 F1 90 <17 bytes VIN>` |
| Read SW Version | 0x22 | Read software version | `22 F1 95` | `62 F1 95 <version data>` |
| Read HW Version | 0x22 | Read hardware version | `22 F1 91` | `62 F1 91 <version data>` |
| Default Session | 0x10 | Enter default session | `10 01` | `50 01 <parameters>` |
| Extended Session | 0x10 | Enter extended session | `10 03` | `50 03 <parameters>` |
| Tester Present | 0x3E | Keep session alive | `3E 00` | `7E 00` |
| ECU Reset | 0x11 | Reset ECU | `11 01` | `51 01` |
| Request Seed | 0x27 | Security access seed | `27 01` | `67 01 <4 bytes seed>` |

---

## Standards Reference

- **ISO 13400**: Road vehicles - Diagnostic communication over Internet Protocol (DoIP)
- **ISO 14229**: Road vehicles - Unified diagnostic services (UDS)
- **RFC 791**: Internet Protocol (IPv4)
- **RFC 768**: User Datagram Protocol (UDP)
- **RFC 793**: Transmission Control Protocol (TCP)

---

## License

MIT License

