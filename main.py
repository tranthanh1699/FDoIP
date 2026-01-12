# main.py
import argparse
import time
import sys
from fdoip.scanner import GatewayScanner, NetworkScanner
from fdoip.client import DoIPClient
from fdoip.interactive import InteractiveController
from fdoip.exceptions import DoIPError
from fdoip.protocol import VehicleAnnouncementMessage

def get_all_local_ips():
    try:
        # Get all IPs associated with hostname
        host_name = socket.gethostname()
        _, _, ip_list = socket.gethostbyname_ex(host_name)
        # Filter out loopback
        return [ip for ip in ip_list if not ip.startswith("127.")]
    except Exception:
        return []

def cmd_scan(args):
    ips_to_scan = []
    if args.bind:
        ips_to_scan = [args.bind]
    else:
        print("Auto-detecting network interfaces...")
        ips_to_scan = get_all_local_ips()
        if not ips_to_scan:
            print("Warning: Could not detect local IPs. Scanning default interface only.")
            ips_to_scan = [None] # Default

    all_gateways = {}

    for bind_ip in ips_to_scan:
        source_desc = bind_ip if bind_ip else "Default Interface"
        print(f"Scanning on interface {source_desc} (Broadcast: {args.broadcast})...")
        try:
            scanner = GatewayScanner(source_ip=bind_ip)
            # Scan with short timeout per interface
            gateways = scanner.scan(timeout=1.0, retries=1, broadcast_ip=args.broadcast)
            
            for ip, payload in gateways:
                if ip not in all_gateways:
                    all_gateways[ip] = payload
        except Exception as e:
            print(f"Skipping interface {source_desc}: {e}")

    if not all_gateways:
        print("\nNo gateways found.")
        return []
    
    print(f"\nFound {len(all_gateways)} gateway(s):")
    results = []
    for i, (ip, payload) in enumerate(all_gateways.items()):
        msg = VehicleAnnouncementMessage(payload)
        print(f"{i+1}. IP: {ip} | {msg}")
        results.append((ip, payload))
        
    return results

def cmd_test_uds(args):
    target_ip = args.ip
    bind_ip = args.bind
    
    # Auto-detection logic
    if not target_ip:
        print("No IP provided, scanning for gateways on all interfaces...")
        
        # Detect IPs
        ips_to_scan = []
        if bind_ip:
            ips_to_scan = [bind_ip]
        else:
            try:
                host_name = socket.gethostname()
                _, _, ip_list = socket.gethostbyname_ex(host_name)
                ips_to_scan = [ip for ip in ip_list if not ip.startswith("127.")]
            except:
                pass
            if not ips_to_scan: ips_to_scan = [None]

        found_gateways = []
        for src_ip in ips_to_scan:
             try:
                 scanner = GatewayScanner(source_ip=src_ip)
                 res = scanner.scan(timeout=0.5, retries=1, broadcast_ip=args.broadcast)
                 if res:
                     # Use the first one found and STOP, also save which bind_ip worked!
                     found_gateways = res
                     if not bind_ip and src_ip: 
                         bind_ip = src_ip # Remember which interface found it
                         print(f"Gateway found on interface {bind_ip}")
                     break
             except:
                 pass

        if not found_gateways:
            print("Error: No gateways found to auto-connect.")
            return
        
        target_ip = found_gateways[0][0]
        msg = VehicleAnnouncementMessage(found_gateways[0][1])
        print(f"Auto-connecting to first gateway: {target_ip} (VIN: {msg.vin.decode('ascii', 'ignore')})\n")

    client = DoIPClient(source_address=int(args.source, 0), source_ip=bind_ip)
    try:
        client.connect(target_ip)
        client.request_activation()
        
        uds_data = bytes.fromhex(args.data)
        client.send_diagnostic(int(args.target, 0), uds_data)
        
        print("Waiting for response...")
        resp = client.wait_for_diagnostic_response()
        print(f"Received UDS Response: {resp.hex().upper()}")
        
    except Exception as e:
        print(f"Error: {e}")
    finally:
        client.disconnect()

def cmd_scan_network(args):
    print("Scanning local network for active devices (ICMP)...")
    scanner = NetworkScanner()
    
    # Broadcasts
    if args.show_broadcast:
        broadcasts = scanner.discover_broadcast_addresses()
        print(f"Broadcast Addresses: {', '.join(broadcasts)}")

    # Scan
    start = time.time()
    active_hosts = scanner.scan()
    duration = time.time() - start
    
    if active_hosts:
        print(f"\nFound {len(active_hosts)} active devices in {duration:.2f}s:")
        for host in active_hosts:
            print(f" - {host}")
    else:
        print("\nNo devices found.")


def main():
    parser = argparse.ArgumentParser(description="FDoIP - DoIP Testing Tool")
    parser.add_argument("--bind", help="Local IP address to bind to (for multi-NIC)", default=None)
    parser.add_argument("--broadcast", help="Broadcast IP address", default="255.255.255.255")
    
    subparsers = parser.add_subparsers(dest="command", help="Command to run")
    
    # Scan Command
    subparsers.add_parser("scan", help="Scan for gateways")
    
    # Test UDS Command
    test_parser = subparsers.add_parser("test_uds", help="Send UDS data to a target")
    test_parser.add_argument("--ip", help="Gateway IP Address (Optional, will scan if omitted)")
    test_parser.add_argument("--source", default="0x0E00", help="Source Address (Hex), default 0x0E00")
    test_parser.add_argument("--target", default="0x1000", help="Target Address (Hex), default 0x1000")
    test_parser.add_argument("--data", required=True, help="UDS Data in Hex (e.g., 22F190)")
    
    # Scan Network Command
    net_parser = subparsers.add_parser("scan_network", help="Scan for all active IP devices on the network")
    net_parser.add_argument("--show-broadcast", action="store_true", help="Show detected broadcast addresses")
    
    # Interactive Command
    subparsers.add_parser("interactive", help="Start Interactive Mode (Scan -> Connect -> UDS)")
    
    args = parser.parse_args()
    
    if args.command == "scan":
        cmd_scan(args)
    elif args.command == "test_uds":
        cmd_test_uds(args)
    elif args.command == "scan_network":
        cmd_scan_network(args)
    elif args.command == "interactive":
        controller = InteractiveController()
        controller.start()
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
