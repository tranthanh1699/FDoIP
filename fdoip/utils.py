import ipaddress
import string


def mac_to_bytes(mac):
    if isinstance(mac, (bytes, bytearray)):
        mac_bytes = bytes(mac)
    else:
        cleaned = mac.replace(":", "").replace("-", "").lower()
        if len(cleaned) != 12 or any(c not in string.hexdigits for c in cleaned):
            raise ValueError("Invalid MAC address")
        mac_bytes = bytes.fromhex(cleaned)
    if len(mac_bytes) != 6:
        raise ValueError("MAC address must be 6 bytes")
    return mac_bytes


def bytes_to_mac(mac_bytes):
    if len(mac_bytes) != 6:
        raise ValueError("MAC address must be 6 bytes")
    return ":".join(f"{b:02X}" for b in mac_bytes)


def ip_to_bytes(ip):
    if isinstance(ip, (bytes, bytearray)):
        ip_bytes = bytes(ip)
        if len(ip_bytes) != 4:
            raise ValueError("IPv4 address must be 4 bytes")
        return ip_bytes
    return ipaddress.IPv4Address(ip).packed


def bytes_to_ip(ip_bytes):
    if len(ip_bytes) != 4:
        raise ValueError("IPv4 address must be 4 bytes")
    return str(ipaddress.IPv4Address(ip_bytes))


def checksum16(data):
    if len(data) % 2:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) + data[i + 1]
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF
