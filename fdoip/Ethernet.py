from dataclasses import dataclass
import struct

from .utils import mac_to_bytes


@dataclass
class EthernetHeader:
    dst_mac: bytes
    src_mac: bytes
    ethertype: int = 0x0800

    def build(self):
        if len(self.dst_mac) != 6 or len(self.src_mac) != 6:
            raise ValueError("MAC addresses must be 6 bytes each")
        return self.dst_mac + self.src_mac + struct.pack("!H", self.ethertype)

    @staticmethod
    def parse(frame):
        if len(frame) < 14:
            raise ValueError("Ethernet frame too short")
        dst = frame[0:6]
        src = frame[6:12]
        ethertype = struct.unpack("!H", frame[12:14])[0]
        return EthernetHeader(dst, src, ethertype), frame[14:]


@dataclass
class EthernetFrame:
    header: EthernetHeader
    payload: bytes

    def build(self):
        return self.header.build() + self.payload

    @staticmethod
    def parse(frame):
        header, payload = EthernetHeader.parse(frame)
        return EthernetFrame(header, payload)


class EthernetLayer:
    def __init__(self, src_mac, dst_mac, ethertype=0x0800):
        self.src_mac = mac_to_bytes(src_mac)
        self.dst_mac = mac_to_bytes(dst_mac)
        self.ethertype = ethertype

    def send(self, payload):
        header = EthernetHeader(self.dst_mac, self.src_mac, self.ethertype)
        return EthernetFrame(header, payload).build()

    def parse(self, frame):
        return EthernetFrame.parse(frame)
