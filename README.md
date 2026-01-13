# FDoIP - DoIP over Ethernet Library

This library builds and parses DoIP over Ethernet with a strict layer chain:
Ethernet II -> IPv4 -> UDP -> DoIP -> UDS. Each layer lives in its own file under `fdoip/`.

Goal: clean, UI-friendly APIs that only build/parse bytes (no sockets). The CLI in `main.py` uses sockets for
scan/connect tests, but the core library remains byte-only.

## Quick Start

```python
from fdoip import EthernetLayer, IPv4Layer, UDPLayer, DoIPLayer, UDSLayer, UDSMessage

eth = EthernetLayer("00:11:22:33:44:55", "AA:BB:CC:DD:EE:FF")
ip = IPv4Layer(eth, "192.168.0.10", "192.168.0.20")
udp = UDPLayer(ip, 13400, 13400)
doip = DoIPLayer(udp)
uds = UDSLayer(doip)

frame = uds.send(UDSMessage(0x22, bytes.fromhex("F190")))
parsed = uds.parse(frame)
print(parsed.service_id, parsed.data.hex())
```

## CLI Usage (main.py)

Interactive flow (scan -> select IP -> connect -> send UDS):
```bash
python main.py interactive
```

Menu options:
- Scan DoIP (UDP broadcast). Prints list of IPs with VIN/Logical Address.
- Connect TCP to selected device.
- Send UDS over TCP (DoIP Diagnostic Message).

Other commands:
```bash
python main.py test_frame
python main.py scan
python main.py scan --connect --select 1
```

Notes:
- Scan uses default broadcast `255.255.255.255`, timeout `1.0s`, retries `2`.
- MAC address is not provided by DoIP discovery; use ARP if needed.

## Data Flow

Build (send):
`UDS.send -> DoIP.send -> UDP.send -> IPv4.send -> Ethernet.send -> bytes`

Parse (receive):
`Ethernet.parse -> IPv4.parse -> UDP.parse -> DoIP.parse -> UDS.parse`

## API Reference

All classes below are exported in `fdoip/__init__.py` for direct import.

### Ethernet (`fdoip/Ethernet.py`)

`EthernetHeader`
- Input: `dst_mac: bytes(6)`, `src_mac: bytes(6)`, `ethertype: int=0x0800`
- `build() -> bytes`
- `parse(frame: bytes) -> (EthernetHeader, payload: bytes)`

`EthernetFrame`
- `header: EthernetHeader`, `payload: bytes`
- `build() -> bytes`
- `parse(frame: bytes) -> EthernetFrame`

`EthernetLayer`
- `EthernetLayer(src_mac, dst_mac, ethertype=0x0800)`
- `send(payload: bytes) -> bytes` (returns raw Ethernet frame)
- `parse(frame: bytes) -> EthernetFrame`

### IPv4 (`fdoip/IPv4.py`)

`IPv4Header`
- Input: `src_ip: bytes(4)`, `dst_ip: bytes(4)`, `ttl=64`, `protocol=17`
- `build(payload_length: int) -> bytes` (auto checksum)
- `parse(data: bytes) -> (IPv4Header, payload: bytes)`

`IPv4Packet`
- `header: IPv4Header`, `payload: bytes`, `eth: EthernetFrame|None`
- `build() -> bytes`
- `parse(data: bytes, eth=None) -> IPv4Packet`

`IPv4Layer`
- `IPv4Layer(ethernet, src_ip, dst_ip, ttl=64, identification=0, protocol=17)`
- `send(payload: bytes) -> bytes` (returns raw Ethernet frame)
- `parse(frame: bytes) -> IPv4Packet`

### UDP (`fdoip/UDP.py`)

`UDPHeader`
- Input: `src_port: int`, `dst_port: int`
- `build(payload_length: int) -> bytes`
- `parse(data: bytes) -> (UDPHeader, payload: bytes)`

`UDPPacket`
- `header: UDPHeader`, `payload: bytes`, `ip: IPv4Packet|None`
- `build() -> bytes`
- `parse(data: bytes, ip=None) -> UDPPacket`

`UDPLayer`
- `UDPLayer(ipv4, src_port=13400, dst_port=13400)`
- `send(payload: bytes) -> bytes` (returns raw Ethernet frame)
- `parse(frame: bytes) -> UDPPacket`

### DoIP (`fdoip/DoIP.py`)

`DoIPHeader`
- Input: `protocol_version=0x02`, `payload_type=0x8001`
- `build(payload_length: int) -> bytes`
- `parse(data: bytes) -> (DoIPHeader, payload: bytes)`

`DoIPMessage`
- `header: DoIPHeader`, `payload: bytes`, `udp: UDPPacket|None`
- `build() -> bytes`
- `parse(data: bytes, udp=None) -> DoIPMessage`

`DoIPLayer`
- `DoIPLayer(udp, protocol_version=0x02)`
- `send(payload: bytes, payload_type=DIAGNOSTIC_MESSAGE) -> bytes` (returns raw Ethernet frame)
- `parse(frame: bytes) -> DoIPMessage`

`DIAGNOSTIC_MESSAGE = 0x8001`

### UDS (`fdoip/UDS.py`)

`UDSMessage`
- `service_id: int`, `data: bytes`, `doip: DoIPMessage|None`
- `build() -> bytes`
- `parse(data: bytes, doip=None) -> UDSMessage`

`UDSLayer`
- `UDSLayer(doip, payload_type=DIAGNOSTIC_MESSAGE)`
- `send(uds_payload: bytes|UDSMessage, payload_type=None) -> bytes`
- `parse(frame: bytes) -> UDSMessage`

### Helpers (`fdoip/utils.py`)

- `mac_to_bytes(mac: str|bytes) -> bytes`
- `bytes_to_mac(mac_bytes: bytes) -> str`
- `ip_to_bytes(ip: str|bytes) -> bytes`
- `bytes_to_ip(ip_bytes: bytes) -> str`
- `checksum16(data: bytes) -> int`

## Notes

- IPv4 options are not supported (IHL = 5 only).
- UDP checksum is left as 0 (not computed).
- Ethernet FCS is not generated or verified.
- `parse(...)` raises `ValueError` for invalid data.

## UI Integration

Send flow:
1. Build the layer chain (Ethernet -> IPv4 -> UDP -> DoIP -> UDS)
2. `frame = uds.send(uds_payload)`
3. Send `frame` via your UI socket/raw interface

Receive flow:
1. Receive raw `frame` bytes
2. `uds_msg = uds.parse(frame)`
3. Read `uds_msg.service_id`, `uds_msg.data`
