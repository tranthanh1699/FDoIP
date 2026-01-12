# FDoIP - DoIP Testing Tool

A python-based tool for testing Diagnostic over IP (DoIP) connections (ISO 13400-2).
This tool is built from scratch, providing a modular architecture for easy integration with automation and UI.

## Features
- **Gateway Scanning**: Discovery of vehicle gateways via UDP broadcast.
- **Network Scanning**: Discovery of all active devices on the local subnet via ICMP (Ping).
- **DoIP Protocol**: Full implementation of DoIP headers, message types, and Alive Checks.
- **Session Maintenance**: 
  - Supports **TCP Keep-Alive**.
  - Automatically handles **Alive Check Requests** from the Gateway.
  - Interactive mode includes a background heartbeat (TesterPresent 3E 80).
- **Multi-NIC Support**: Can bind to specific network interfaces using `--bind`.
- **UDS Support**: Send and receive Unified Diagnostic Services (UDS) messages with proper ACK handling.

## Installation

1.  Clone the repository.
2.  Create a virtual environment:
    ```bash
    python -m venv venv
    .\venv\Scripts\activate
    ```
3.  Run the tool (no external dependencies required).

## Usage Guide (CLI)

The tool works via the `main.py` CLI.

### 1. Interactive Mode (Recommended)
The best way to explore. Allows scanning, selecting a device, and running a continuous session with Keep-Alive.
```bash
python main.py interactive
```

### 2. Network Scanning
Scan the local subnet (e.g., 192.168.1.x) to find all active IP devices (useful if DoIP discovery fails).
```bash
python main.py scan_network
# Show broadcast addresses of interfaces
python main.py scan_network --show-broadcast
```

### 3. Gateway Scanning (DoIP Discovery)
Standard DoIP UDP broadcast discovery.
```bash
python main.py scan
```

### 4. Single UDS Command
Send a one-off UDS command and disconnect.
```bash
# Auto-scan and send
python main.py test_uds --data 22F190

# Direct IP
python main.py test_uds --ip 192.168.1.50 --data 22F190
```

---

## API Reference (For GUI/Automation Integration)

This project is designed to be used as a backend library for a GUI application. Below are the key classes and methods to use.

### 1. Network Discovery (`fdoip.scanner`)

**Class: `NetworkScanner`**
Used to find devices on the network before attempting DoIP connection.

| Method | Returns | Description |
| :--- | :--- | :--- |
| `scan(subnets=None)` | `List[str]` | Scans standard subnets of local interfaces. Returns a sorted list of active IP addresses (e.g. `['192.168.1.50', ...]`). Uses multi-threading. |
| `discover_broadcast_addresses()` | `List[str]` | Returns a list of broadcast addresses for active interfaces (e.g. `['192.168.1.255']`). |

**Class: `GatewayScanner`**
Used for standard DoIP vehicle discovery (UDP 13400).

| Method | Returns | Description |
| :--- | :--- | :--- |
| `scan(timeout=1.2)` | `List[Tuple[str, bytes]]` | Returns a list of found gateways. Each item is `(IP, Payload)`. |

### 2. Protocol & Connection (`fdoip.client`)

**Class: `DoIPClient`**
The main class for managing a DoIP session.

**Initialization:**
```python
client = DoIPClient(source_address=0x0E00)
```

**Methods:**

| Method | Arguments | Returns | Description |
| :--- | :--- | :--- | :--- |
| `connect` | `ip: str, port: int=13400` | `None` | Establishes TCP connection. Raises `ConnectionError` on failure. |
| `request_activation` | `activation_type=0x00` | `None` | Performs Routing Activation. Raises `RoutingActivationError` if rejected. |
| `send_diagnostic` | `target_address: int, data: bytes` | `None` | Sends a UDS payload wrapped in a DoIP Diagnostic Message. |
| `wait_for_diagnostic_response` | `timeout=2.0` | `bytes` | Waits for and returns the *raw UDS response* (bytes). Handles intermediate ACKs automatically. Raises `TimeoutError`. |
| `disconnect` | None | `None` | Closes the connection. |

### 3. Session Maintenance (Heartbeat)

For a GUI, you must maintain the session to prevent the ECU from timing out (e.g., returning to Default Session S3 timeout).

**Automatic Helper:**
The `DoIPClient` class now provides built-in methods to handle this background thread safely.

| Method | Arguments | Description |
| :--- | :--- | :--- |
| `start_tester_present_thread` | `interval=2.0` | Starts a daemon thread that sends `3E 80` every `interval` seconds. |
| `stop_tester_present_thread` | None | Stops the background thread safely. |

**Example Logic:**
```python
client.connect(ip)
client.request_activation()
# Start heartbeat
client.start_tester_present_thread()

# ... Send other UDS commands ...

# Stop heartbeat before disconnecting
client.stop_tester_present_thread()
client.disconnect()
```

## Project Structure
- `fdoip/`: Core library package.
  - `scanner.py`: Discovery logic.
  - `client.py`: Main DoIP client logic.
  - `transport.py`: Low-level TCP handling.
  - `protocol.py`: Frame packing/unpacking.
  - `interactive.py`: Console-based interactive mode implementation.
- `main.py`: Command Line Interface entry point.
