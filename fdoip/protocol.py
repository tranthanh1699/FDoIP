# fdoip/protocol.py
import struct
from .constants import DoIPVersion, PayloadType
from .exceptions import ProtocolError

class DoIPHeader:
    """
    Represents the 8-byte DoIP Header
    Byte 0: Protocol Version
    Byte 1: Inverse Protocol Version (0xFF ^ Version)
    Byte 2-3: Payload Type
    Byte 4-7: Payload Length
    """
    STRUCT_FMT = "!BBHL" # Big-endian: u8, u8, u16, u32
    SIZE = 8

    def __init__(self, version, payload_type, payload_length):
        self.version = version
        self.payload_type = payload_type
        self.payload_length = payload_length

    def pack(self) -> bytes:
        inv_version = 0xFF ^ self.version
        return struct.pack(self.STRUCT_FMT, self.version, inv_version, self.payload_type, self.payload_length)

    @classmethod
    def unpack(cls, data: bytes):
        if len(data) < cls.SIZE:
            raise ProtocolError(f"Header too short: {len(data)}")
        
        ver, inv_ver, p_type, p_len = struct.unpack(cls.STRUCT_FMT, data[:cls.SIZE])
        
        if (ver ^ inv_ver) != 0xFF:
            raise ProtocolError(f"Inverse version mismatch: ver={ver}, inv={inv_ver}")
            
        return cls(ver, p_type, p_len)

class DoIPMessage:
    """Base class for DoIP Messages"""
    PAYLOAD_TYPE = 0x0000

    def __init__(self, payload: bytes = b''):
        self.payload = payload

    def pack(self) -> bytes:
        """Packs the internal payload with a specialized structure if needed"""
        return self.payload

    def to_bytes(self, version=DoIPVersion.ISO_13400_2_2012) -> bytes:
        """Generates full DoIP Frame (Header + Payload)"""
        packed_payload = self.pack()
        header = DoIPHeader(version, self.PAYLOAD_TYPE, len(packed_payload))
        return header.pack() + packed_payload

    @classmethod
    def from_bytes(cls, data: bytes):
        """Not typically used directly, handled by transport reading header first"""
        pass

# --- Specific Message Types ---

class VehicleIdentificationRequest(DoIPMessage):
    PAYLOAD_TYPE = PayloadType.VehicleIdentificationRequest

    def __init__(self):
        super().__init__(b'')

class VehicleAnnouncementMessage(DoIPMessage):
    PAYLOAD_TYPE = PayloadType.VehicleAnnouncementMessage
    
    def __init__(self, data: bytes):
        super().__init__(data)
        # Structure ISO 13400-2:
        # VIN (17), Logical Addr (2), EID (6), GID (6), FurtherAction (1), SyncStatus (1) = 33 bytes
        self.vin = b''
        self.logical_address = 0
        self.eid = b''
        self.gid = b''
        
        if len(data) >= 31: # Min length usually covers up to GID
             self.vin = data[0:17]
             self.logical_address = struct.unpack("!H", data[17:19])[0]
             self.eid = data[19:25]
             self.gid = data[25:31]
             
    def __str__(self):
        try:
            vin_str = self.vin.decode('ascii', errors='ignore')
        except:
            vin_str = self.vin.hex()
        return f"VIN: {vin_str}, LA: {hex(self.logical_address)}, EID: {self.eid.hex()}, GID: {self.gid.hex()}"

class RoutingActivationRequest(DoIPMessage):
    PAYLOAD_TYPE = PayloadType.RoutingActivationRequest
    
    def __init__(self, source_address: int, activation_type: int, reserved: int = 0x00000000):
        self.source_address = source_address
        self.activation_type = activation_type
        self.reserved = reserved
        super().__init__()

    def pack(self) -> bytes:
        return struct.pack("!HB4s", self.source_address, self.activation_type, struct.pack("!I", self.reserved))

class DiagnosticMessage(DoIPMessage):
    PAYLOAD_TYPE = PayloadType.DiagnosticMessage

    def __init__(self, source_address: int, target_address: int, user_data: bytes):
        self.source_address = source_address
        self.target_address = target_address
        self.user_data = user_data
        super().__init__()

    def pack(self) -> bytes:
        # SA (2), TA (2), UserData (N)
        return struct.pack("!HH", self.source_address, self.target_address) + self.user_data
        
class AliveCheckResponse(DoIPMessage):
    PAYLOAD_TYPE = PayloadType.AliveCheckResponse
    
    def __init__(self, source_address: int):
        self.source_address = source_address
        super().__init__()
        
    def pack(self) -> bytes:
        return struct.pack("!H", self.source_address)

# Helper for unpacking payload based on type
def parse_payload(payload_type, data: bytes):
    if payload_type == PayloadType.DiagnosticMessage:
        sa, ta = struct.unpack("!HH", data[:4])
        user_data = data[4:]
        return DiagnosticMessage(sa, ta, user_data)
    elif payload_type == PayloadType.VehicleAnnouncementMessage:
        return VehicleAnnouncementMessage(data)
        
    return DoIPMessage(data)
