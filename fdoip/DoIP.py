from dataclasses import dataclass
import struct

from .UDP import UDPPacket
from .constants import DOIP_DIAGNOSTIC_MESSAGE

# Alias for backward compatibility
DIAGNOSTIC_MESSAGE = DOIP_DIAGNOSTIC_MESSAGE


@dataclass
class DoIPHeader:
    protocol_version: int = 0x02
    inverse_version: int = None
    payload_type: int = DIAGNOSTIC_MESSAGE
    payload_length: int = 0

    def build(self, payload_length):
        inverse = self.inverse_version
        if inverse is None:
            inverse = self.protocol_version ^ 0xFF
        self.payload_length = payload_length
        return struct.pack("!BBHI", self.protocol_version, inverse, self.payload_type, payload_length)

    @staticmethod
    def parse(data):
        if len(data) < 8:
            raise ValueError("DoIP header too short")
        protocol_version, inverse, payload_type, payload_length = struct.unpack("!BBHI", data[:8])
        if (protocol_version ^ inverse) != 0xFF:
            raise ValueError("DoIP inverse version mismatch")
        header = DoIPHeader(
            protocol_version=protocol_version,
            inverse_version=inverse,
            payload_type=payload_type,
            payload_length=payload_length,
        )
        payload = data[8:]
        if payload_length <= len(payload):
            payload = payload[:payload_length]
        return header, payload


@dataclass
class DoIPMessage:
    header: DoIPHeader
    payload: bytes
    udp: UDPPacket = None

    def build(self):
        return self.header.build(len(self.payload)) + self.payload

    @staticmethod
    def parse(data, udp=None):
        header, payload = DoIPHeader.parse(data)
        return DoIPMessage(header, payload, udp)


class DoIPLayer:
    def __init__(self, udp, protocol_version=0x02):
        self.udp = udp
        self.protocol_version = protocol_version

    def send(self, payload, payload_type=DIAGNOSTIC_MESSAGE):
        header = DoIPHeader(protocol_version=self.protocol_version, payload_type=payload_type)
        doip_bytes = header.build(len(payload))
        return self.udp.send(doip_bytes + payload)

    def parse(self, frame):
        udp_packet = self.udp.parse(frame)
        return DoIPMessage.parse(udp_packet.payload, udp_packet)
