from dataclasses import dataclass
import struct

from .utils import ip_to_bytes, checksum16
from .Ethernet import EthernetFrame


@dataclass
class IPv4Header:
    src_ip: bytes
    dst_ip: bytes
    ttl: int = 64
    protocol: int = 17
    identification: int = 0
    flags: int = 2
    fragment_offset: int = 0
    tos: int = 0
    checksum: int = 0

    def build(self, payload_length):
        version = 4
        ihl = 5
        ver_ihl = (version << 4) | ihl
        total_length = 20 + payload_length
        flags_offset = (self.flags << 13) | self.fragment_offset
        header = struct.pack(
            "!BBHHHBBH4s4s",
            ver_ihl,
            self.tos,
            total_length,
            self.identification,
            flags_offset,
            self.ttl,
            self.protocol,
            0,
            self.src_ip,
            self.dst_ip,
        )
        self.checksum = checksum16(header)
        return struct.pack(
            "!BBHHHBBH4s4s",
            ver_ihl,
            self.tos,
            total_length,
            self.identification,
            flags_offset,
            self.ttl,
            self.protocol,
            self.checksum,
            self.src_ip,
            self.dst_ip,
        )

    @staticmethod
    def parse(data):
        if len(data) < 20:
            raise ValueError("IPv4 packet too short")
        (
            ver_ihl,
            tos,
            total_length,
            identification,
            flags_offset,
            ttl,
            protocol,
            checksum,
            src_ip,
            dst_ip,
        ) = struct.unpack("!BBHHHBBH4s4s", data[:20])
        version = ver_ihl >> 4
        ihl = ver_ihl & 0x0F
        if version != 4:
            raise ValueError("Not an IPv4 packet")
        if ihl != 5:
            raise ValueError("IPv4 options not supported")
        if total_length > len(data):
            raise ValueError("IPv4 total length exceeds buffer")
        flags = flags_offset >> 13
        fragment_offset = flags_offset & 0x1FFF
        payload = data[ihl * 4 : total_length]
        header = IPv4Header(
            src_ip=src_ip,
            dst_ip=dst_ip,
            ttl=ttl,
            protocol=protocol,
            identification=identification,
            flags=flags,
            fragment_offset=fragment_offset,
            tos=tos,
            checksum=checksum,
        )
        return header, payload


@dataclass
class IPv4Packet:
    header: IPv4Header
    payload: bytes
    eth: EthernetFrame = None

    def build(self):
        return self.header.build(len(self.payload)) + self.payload

    @staticmethod
    def parse(data, eth=None):
        header, payload = IPv4Header.parse(data)
        return IPv4Packet(header, payload, eth)


class IPv4Layer:
    def __init__(self, ethernet, src_ip, dst_ip, ttl=64, identification=0, protocol=17):
        self.ethernet = ethernet
        self.src_ip = ip_to_bytes(src_ip)
        self.dst_ip = ip_to_bytes(dst_ip)
        self.ttl = ttl
        self.identification = identification
        self.protocol = protocol

    def send(self, payload):
        header = IPv4Header(
            src_ip=self.src_ip,
            dst_ip=self.dst_ip,
            ttl=self.ttl,
            protocol=self.protocol,
            identification=self.identification,
        )
        ip_bytes = header.build(len(payload))
        return self.ethernet.send(ip_bytes + payload)

    def parse(self, frame):
        eth_frame = self.ethernet.parse(frame)
        if eth_frame.header.ethertype != 0x0800:
            raise ValueError("EtherType is not IPv4")
        return IPv4Packet.parse(eth_frame.payload, eth_frame)
