# fdoip/scanner.py
import socket
import time
from .protocol import DoIPHeader, PayloadType
from .exceptions import DoIPError
from .utils import get_all_interfaces
import threading
import subprocess
import ipaddress
import platform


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

class NetworkScanner:
    """
    General Network Scanner using ICMP (Ping).
    """
    
    @staticmethod
    def discover_broadcast_addresses():
        """
        Returns a list of broadcast addresses for all active IPv4 interfaces.
        """
        interfaces = get_all_interfaces()
        return [iface['broadcast'] for iface in interfaces]

    @staticmethod
    def _ping_host(ip, active_hosts):
        """
        Pings a single host and adds to active_hosts if successful.
        """
        param = '-n' if platform.system().lower() == 'windows' else '-c'
        command = ['ping', param, '1', '-w', '200', ip] # 200ms timeout
        
        try:
            # hiding output
            subprocess.check_output(command, stderr=subprocess.STDOUT)
            active_hosts.append(ip)
        except subprocess.CalledProcessError:
            pass

    def scan(self, subnets=None):
        """
        Scans given subnets (or auto-detected ones) for active devices.
        Returns a list of active IP addresses.
        """
        if subnets is None:
            interfaces = get_all_interfaces()
            # Calculate /24 network for each interface to scan
            # Note: This is a simplification. We'll scan the .1 to .254 range of the subnet.
            networks = []
            for iface in interfaces:
                try:
                    net = ipaddress.IPv4Network(f"{iface['ip']}/{iface['mask']}", strict=False)
                    networks.append(net)
                except:
                    pass
        else:
            # Assume subnets are list of query strings or networks
            networks = [ipaddress.IPv4Network(s, strict=False) for s in subnets]
            
        active_hosts = []
        threads = []
        
        print(f"Scanning {len(networks)} networks...")
        
        for net in networks:
            # Iterate over all hosts in the network (skipping network and broadcast)
            for ip in net.hosts():
                ip_str = str(ip)
                t = threading.Thread(target=self._ping_host, args=(ip_str, active_hosts))
                t.start()
                threads.append(t)
                
                # Throttle thread creation slightly to avoid OS limits if needed, 
                # but usually fine for /24. 
                # To speed up, we don't join immediately.
        
        # Wait for all threads
        for t in threads:
            t.join()
            
        return sorted(active_hosts)

