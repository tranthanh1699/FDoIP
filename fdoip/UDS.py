from dataclasses import dataclass

from .DoIP import DoIPMessage
from .constants import DOIP_DIAGNOSTIC_MESSAGE


@dataclass
class UDSMessage:
    service_id: int
    data: bytes
    doip: DoIPMessage = None

    def build(self):
        return bytes([self.service_id]) + self.data

    @staticmethod
    def parse(data, doip=None):
        if not data:
            raise ValueError("UDS payload is empty")
        return UDSMessage(data[0], data[1:], doip)


class UDSLayer:
    def __init__(self, doip, payload_type=DOIP_DIAGNOSTIC_MESSAGE):
        self.doip = doip
        self.payload_type = payload_type

    def send(self, uds_payload, payload_type=None):
        if isinstance(uds_payload, UDSMessage):
            payload = uds_payload.build()
        else:
            payload = uds_payload
        if payload_type is None:
            payload_type = self.payload_type
        return self.doip.send(payload, payload_type=payload_type)

    def parse(self, frame):
        doip_msg = self.doip.parse(frame)
        return UDSMessage.parse(doip_msg.payload, doip_msg)
