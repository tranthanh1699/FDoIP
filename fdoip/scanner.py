# fdoip/scanner.py
import socket
import time
from .protocol import DoIPHeader, PayloadType
from .exceptions import DoIPError

class GatewayScanner:
    """
    Scans for DoIP Gateways using UDP Broadcast.
    """
    def __init__(self, port: int = 13400, source_ip: str = None):
        self.port = port
        self.source_ip = source_ip

    def scan(self, timeout=1.2, retries=2, broadcast_ip='255.255.255.255'):
        """
        Sends VehicleIdentificationRequest and waits for VehicleAnnouncementMessage.
        Returns a list of tuples: (ip, payload_data)
        """
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.settimeout(timeout)
        
        if self.source_ip:
            try:
                sock.bind((self.source_ip, 0))
            except Exception as e:
                print(f"[Warning] Failed to bind scanner to {self.source_ip}: {e}")

        # Construct Request (Vehicle Identification Request)
        # 02 FD 00 01 00 00 00 00
        req_bytes = b'\x02\xFD\x00\x01\x00\x00\x00\x00' 
        
        gateways = {} # Use dict to dedup by IP
        
        try:
            for i in range(retries):
                sock.sendto(req_bytes, (broadcast_ip, self.port))
                
                # Listen for responses until timeout
                start_time = time.time()
                while (time.time() - start_time) < timeout:
                    try:
                        data, addr = sock.recvfrom(4096)
                        ip = addr[0]
                        
                        if len(data) >= 8:
                            # Parse Header roughly to check type
                            # Ver(1), Inv(1), Type(2), Len(4)
                            if data[2] == 0x00 and data[3] == 0x04: # VehicleAnnouncementMessage
                                # Found a gateway
                                if ip not in gateways:
                                    gateways[ip] = data[8:] # Store payload
                    except socket.timeout:
                        break
                    except Exception:
                        pass
        except Exception as e:
            raise DoIPError(f"Scanner error: {e}")
        finally:
            sock.close()
            
        return list(gateways.items())
