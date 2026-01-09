# fdoip/client.py
import time
from .transport import DoIPConnection
from .protocol import (
    RoutingActivationRequest, 
    DiagnosticMessage, 
    parse_payload
)
from .constants import PayloadType, RoutingResponseCode, DiagnosticAckCode
from .exceptions import RoutingActivationError, DoIPError, TimeoutError

class DoIPClient:
    """
    High-level DoIP Client.
    Manages connection, routing activation, and UDS messaging.
    """
    def __init__(self, source_address: int, source_ip: str = None):
        self.source_address = source_address
        self.source_ip = source_ip
        self.connection = None
        self.target_address = None
        
    def connect(self, ip: str, port: int = 13400):
        self.connection = DoIPConnection(target_ip=ip, target_port=port, source_ip=self.source_ip)
        self.connection.connect()
        print(f"[Client] Connected to {ip}:{port}")
        
    def disconnect(self):
        if self.connection:
            self.connection.disconnect()
            
    def request_activation(self, activation_type=0x00, reserved=0x00000000):
        if not self.connection:
            raise DoIPError("Not connected")
            
        req = RoutingActivationRequest(self.source_address, activation_type, reserved)
        self.connection.send(req.to_bytes())
        
        # Wait for response
        header, payload = self.connection.read_frame(timeout=2.0)
        
        if not header:
             raise DoIPError("Connection closed during activation")

        if header.payload_type == PayloadType.RoutingActivationResponse:
             if len(payload) < 5:
                  raise DoIPError("Invalid Routing Activation Response length")
             
             # Payload: SA_Test(2), SA_ECU(2), Code(1), ...
             code = payload[4]
             if code != RoutingResponseCode.Success:
                 raise RoutingActivationError(f"Routing Activation Failed with code: {hex(code)}")
                 
             print("[Client] Routing Activation Successful")
        else:
             raise DoIPError(f"Unexpected response to activation: {hex(header.payload_type)}")

    def send_diagnostic(self, target_address: int, data: bytes):
        if not self.connection:
            raise DoIPError("Not connected")
            
        self.target_address = target_address
        msg = DiagnosticMessage(self.source_address, target_address, data)
        self.connection.send(msg.to_bytes())
        print(f"[Client] Sent UDS: {data.hex().upper()}")
        
    def wait_for_diagnostic_response(self, timeout=2.5) -> bytes:
        """
        Waits for a diagnostic message response.
        Handles intermediate ACK/NACK messages.
        """
        start_time = time.time()
        
        while (time.time() - start_time) < timeout:
            try:
                # Use remaining time as timeout
                remaining = timeout - (time.time() - start_time)
                if remaining <= 0: break
                
                header, payload = self.connection.read_frame(timeout=remaining)
                if not header:
                    raise DoIPError("Connection closed while waiting for response")
                
                ptype = header.payload_type
                
                if ptype == PayloadType.DiagnosticMessagePositiveAck: # 0x8002
                    # ISO 13400-2: SA(2), TA(2), ACK Code(1), Previous Diag Data(N)
                    # Just log it
                    print("[Client] Received Diagnostic ACK")
                    
                elif ptype == PayloadType.DiagnosticMessageNegativeAck: # 0x8003
                    raise DoIPError("Network Layer Negative Acknowledge (NACK) received")
                    
                elif ptype == PayloadType.DiagnosticMessage: # 0x8001
                    msg = parse_payload(ptype, payload)
                    if isinstance(msg, DiagnosticMessage):
                         # Check logical address match (Optional but good)
                         if msg.source_address == self.target_address:
                             return msg.user_data
                         else:
                             print(f"[Client] Ignored Diag message from {hex(msg.source_address)}")
                             
                elif ptype == PayloadType.AliveCheckRequest: # 0x0007
                     # Should respond with Alive Check Response (0x0008)
                     print("[Client] Received Alive Check Request, responding...")
                     from .protocol import AliveCheckResponse
                     resp = AliveCheckResponse(self.source_address)
                     self.connection.send(resp.to_bytes())

                else:
                    print(f"[Client] Ignored message type: {hex(ptype)}")
                     
            except TimeoutError:
                break
                
        raise TimeoutError("Wait for diagnostic response timed out")
