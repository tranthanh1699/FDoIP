from dataclasses import dataclass
import struct

from .IPv4 import IPv4Packet


@dataclass
class UDPHeader:
    src_port: int
    dst_port: int
    length: int = 0
    checksum: int = 0

    def build(self, payload_length):
        self.length = 8 + payload_length
        return struct.pack("!HHHH", self.src_port, self.dst_port, self.length, self.checksum)

    @staticmethod
    def parse(data):
        if len(data) < 8:
            raise ValueError("UDP packet too short")
        src_port, dst_port, length, checksum = struct.unpack("!HHHH", data[:8])
        if length < 8:
            raise ValueError("Invalid UDP length")
        if length > len(data):
            raise ValueError("UDP length exceeds buffer")
        payload = data[8:length]
        header = UDPHeader(src_port, dst_port, length, checksum)
        return header, payload


@dataclass
class UDPPacket:
    header: UDPHeader
    payload: bytes
    ip: IPv4Packet = None

    def build(self):
        return self.header.build(len(self.payload)) + self.payload

    @staticmethod
    def parse(data, ip=None):
        header, payload = UDPHeader.parse(data)
        return UDPPacket(header, payload, ip)


class UDPLayer:
    def __init__(self, ipv4, src_port=13400, dst_port=13400):
        self.ipv4 = ipv4
        self.src_port = src_port
        self.dst_port = dst_port

    def send(self, payload):
        header = UDPHeader(self.src_port, self.dst_port)
        udp_bytes = header.build(len(payload))
        return self.ipv4.send(udp_bytes + payload)

    def parse(self, frame):
        ip_packet = self.ipv4.parse(frame)
        return UDPPacket.parse(ip_packet.payload, ip_packet)
