# FDoIP - DoIP Testing Tool

A python-based tool for testing Diagnostic over IP (DoIP) connections (ISO 13400-2).
This tool is built from scratch, providing a modular architecture for easy integration with automation and UI.

## Features
- **Gateway Scanning**: Discovery of vehicle gateways via UDP broadcast.
- **DoIP Protocol**: Full implementation of DoIP headers, message types, and Alive Checks.
- **Session Maintenance**: 
  - Supports **TCP Keep-Alive**.
  - Automatically handles **Alive Check Requests** from the Gateway during idle times or long-pending operations.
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

## Usage Guide (main.py)

The tool works via the `main.py` CLI. There are two main modes: `scan` (to find cars) and `test_uds` (to send commands).

### 1. Gateway Scanning (Tìm kiếm thiết bị)
The tool automatically scans all available network interfaces (Wifi, Ethernet, etc.) to find DoIP Gateways.

**Automatic Scan (Recommended):**
Just run scan, it will try every network card.
```bash
python main.py scan
```

**Scan using a specific Network Card (Optional):**
If you want to force scanning on a specific IP/Interface:
```bash
python main.py scan --bind 192.168.1.10
```

### 2. UDS Testing (Gửi lệnh chẩn đoán)
Use this to connect to a gateway and send UDS commands.

**Automatic Connection (Auto Scan & Connect):**
Run this command without IP. The tool will:
1. Scan all network interfaces.
2. Find the first Gateway.
3. Auto-connect and send the UDS command.
```bash
# Just specify the UDS data (e.g., 22F190)
python main.py test_uds --data 22F190
```

**Direct Connection (No Scan):**
If you know the IP already:
```bash
python main.py test_uds --ip 192.168.1.50 --data 22F190
```

**Specify Source/Target Addresses:**
Default Source is `0x0E00` (Tester) and Target is `0x1000`. You can change them:
```bash
python main.py test_uds --ip 192.168.1.50 --source 0x0E80 --target 0x1010 --data 22F190
```

### Session Maintenance
The library (`fdoip`) ensures the session is maintained:
1.  **Transport Layer**: TCP Keep-Alive is enabled on sockets.
2.  **Protocol Layer**: The client automatically responds to `AliveCheckRequest` (0x0007) messages from the Gateway while waiting for responses, preventing disconnection.

## Project Structure
- `fdoip/`: Core library package (Client, Protocol, Transport, Scanner).
- `main.py`: Command Line Interface.
