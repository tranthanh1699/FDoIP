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

### Wrapper Class for GUI Applications

For easier GUI integration, use this wrapper class:

```python
class DoIPConnection:
    """Wrapper class for GUI integration"""
    
    def __init__(self, ip_address, source_addr=0x0E00, target_addr=0x1000):
        self.session = DoIPSession(
            host=ip_address,
            source_address=source_addr,
            target_address=target_addr,
            timeout=3.0
        )
        self.connected = False
    
    def connect(self):
        """Connect to device"""
        try:
            self.session.connect()
            if not self.session.activate_routing():
                self.session.disconnect()
                raise ConnectionError("Routing activation failed")
            self.connected = True
            return True
        except Exception as e:
            self.connected = False
            raise ConnectionError(f"Connection failed: {e}")
    
    def disconnect(self):
        """Disconnect from device"""
        if self.connected:
            try:
                self.session.deactivate_routing()
            except:
                pass
            self.session.disconnect()
            self.connected = False
    
    def is_connected(self):
        """Check connection status"""
        return self.connected and self.session.is_connected()
    
    def send_uds_command(self, uds_hex_string):
        """Send UDS command and return parsed response"""
        if not self.is_connected():
            return {'success': False, 'message': 'Not connected'}
        
        try:
            uds_bytes = bytes.fromhex(uds_hex_string.replace(" ", ""))
            self.session.send_diagnostic(uds_bytes)
            response = self.session.recv_diagnostic_response()
            
            if response is None:
                return {'success': False, 'message': 'Timeout'}
            
            src_addr, tgt_addr, data = response
            is_negative = (data[0] == 0x7F and len(data) >= 3)
            
            return {
                'success': not is_negative,
                'data': data.hex().upper(),
                'source_address': src_addr,
                'target_address': tgt_addr,
                'type': 'negative' if is_negative else 'positive',
                'nrc': data[2] if is_negative else None
            }
        except Exception as e:
            return {'success': False, 'message': f'Error: {str(e)}'}

# Usage in GUI
connection = DoIPConnection("192.168.1.10")
connection.connect()
result = connection.send_uds_command("22F190")
if result['success']:
    print(f"Response: {result['data']}")
connection.disconnect()
```

### Threading for GUI

Always run network operations in background threads to prevent GUI freezing:

```python
from threading import Thread

def scan_in_background(callback):
    def worker():
        devices = scan_devices(timeout=10.0)
        callback(devices)  # Update GUI from main thread
    
    thread = Thread(target=worker)
    thread.daemon = True
    thread.start()
```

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

