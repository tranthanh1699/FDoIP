# main.py - FDoIP CLI Testing Tool
import argparse
import socket
import time
import sys

from fdoip import DoIPHeader, DoIPSession
from fdoip.utils import bytes_to_ip


# DoIP Constants
DOIP_UDP_PORT = 13400
DOIP_TCP_PORT = 13400
DOIP_VID_REQUEST = 0x0001
DOIP_VID_RESPONSE = 0x0004
DOIP_ROUTING_ACTIVATION_REQUEST = 0x0005
DOIP_ROUTING_ACTIVATION_RESPONSE = 0x0006
DOIP_ALIVE_CHECK_REQUEST = 0x0007
DOIP_ALIVE_CHECK_RESPONSE = 0x0008
DOIP_DIAGNOSTIC_MESSAGE = 0x8001
DEFAULT_BROADCAST = "255.255.255.255"
DEFAULT_SCAN_TIMEOUT = 10.0
DEFAULT_SCAN_RETRIES = 2


def parse_hex(value):
    """Parse hex string to bytes (supports spaces, 0x prefix)."""
    cleaned = value.replace(" ", "").replace("0x", "").replace("0X", "")
    if not cleaned:
        return b""
    try:
        return bytes.fromhex(cleaned)
    except ValueError:
        print(f"Invalid hex string: {value}")
        return b""


def build_vid_request():
    """Build DoIP Vehicle Identification Request message."""
    header = DoIPHeader(payload_type=DOIP_VID_REQUEST)
    return header.build(0)


def parse_vehicle_id_response(payload):
    """
    Parse DoIP Vehicle Identification Response payload.

    Returns:
        dict with keys: vin, logical_addr, eid, gid, further_action
        or None if invalid
    """
    if len(payload) < 32:
        return None
    vin = payload[0:17].decode("ascii", errors="ignore").strip("\x00")
    logical_addr = int.from_bytes(payload[17:19], "big")
    eid = payload[19:25].hex().upper()
    gid = payload[25:31].hex().upper()
    further_action = payload[31]
    return {
        "vin": vin,
        "logical_addr": logical_addr,
        "eid": eid,
        "gid": gid,
        "further_action": further_action,
    }


def scan_doip_devices(broadcast_ip=DEFAULT_BROADCAST, bind_ip=None, timeout=DEFAULT_SCAN_TIMEOUT, retries=DEFAULT_SCAN_RETRIES):
    """
    Scan for DoIP devices on network using UDP broadcast.

    Args:
        broadcast_ip: Broadcast IP address
        bind_ip: Local IP to bind (None = any)
        timeout: Total scan timeout in seconds (waits for cyclic messages)
        retries: Number of retry attempts (default: 2)

    Returns:
        List of tuples: [(ip, vehicle_info_dict), ...]
    """
    results = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Set socket timeout to 0.5s to not block too long on each recv
        sock.settimeout(0.5)

        # Try to bind to DoIP port, fallback to any port
        try:
            sock.bind((bind_ip or "", DOIP_UDP_PORT))
        except OSError:
            sock.bind((bind_ip or "", 0))

        request = build_vid_request()

        # Send requests multiple times
        for i in range(retries):
            sock.sendto(request, (broadcast_ip, DOIP_UDP_PORT))

        # Mark start time
        start_time = time.time()
        print(f"[Scan started at {time.strftime('%H:%M:%S', time.localtime(start_time))}, listening for {timeout}s...]")
        
        end_time = start_time + timeout

        while time.time() < end_time:
            remaining = end_time - time.time()
            if remaining <= 0:
                break

            try:
                data, addr = sock.recvfrom(4096)
                ip = addr[0]

                # Parse DoIP header
                try:
                    header, payload = DoIPHeader.parse(data)
                except ValueError:
                    continue

                # Store result
                if header.payload_type == DOIP_VID_RESPONSE:
                    vehicle_info = parse_vehicle_id_response(payload)
                    if vehicle_info and ip not in results:
                        results[ip] = vehicle_info
                        print(f"[Found device: {ip} - VIN: {vehicle_info['vin']}]")

            except socket.timeout:
                # Timeout on recv, continue listening until end_time
                continue
            except OSError:
                break

        # Mark end time
        end_time_actual = time.time()
        duration = end_time_actual - start_time
        print(f"[Scan ended at {time.strftime('%H:%M:%S', time.localtime(end_time_actual))}, duration: {duration:.2f}s]")

    finally:
        sock.close()

    # Convert to sorted list
    return sorted(results.items())


def print_scan_results(results):
    """Print scan results in a formatted table."""
    if not results:
        print("No DoIP devices found.")
        return

    print(f"\nFound {len(results)} DoIP device(s):\n")
    print(f"{'#':<4} {'IP Address':<16} {'VIN':<18} {'Logical Addr':<13} {'EID':<14} {'GID':<14}")
    print("-" * 95)

    for i, (ip, info) in enumerate(results, start=1):
        print(
            f"{i:<4} {ip:<16} {info['vin']:<18} "
            f"0x{info['logical_addr']:04X}{' ':<8} {info['eid']:<14} {info['gid']:<14}"
        )
    print()


def prompt_input(message, default=None):
    """Prompt user for input with optional default value."""
    if default is not None:
        value = input(f"{message} [{default}]: ").strip()
        return value if value else default
    else:
        return input(f"{message}: ").strip()


def prompt_int_hex(message, default_hex):
    """Prompt user for hex integer input."""
    value = prompt_input(message, default_hex)
    try:
        return int(value, 16)
    except ValueError:
        print(f"Invalid hex value: {value}, using default {default_hex}")
        return int(default_hex, 16)


def interactive_cli():
    """
    Interactive CLI for DoIP testing.

    Workflow:
    1. Scan for devices (20s)
    2. Select device index or quit
    3. Configure source/target addresses
    4. Connect via TCP
    5. Send UDS commands in a loop
    """
    print("=" * 60)
    print("FDoIP - Interactive DoIP Testing CLI")
    print("=" * 60)

    session = None

    try:
        # Step 1: Auto scan on startup
        print("\n[Scanning for DoIP devices (10s timeout)...]")
        scan_results = scan_doip_devices()
        print_scan_results(scan_results)

        if not scan_results:
            print("\n[!] No devices found. Exiting.")
            return

        # Step 2: Select device or quit
        while True:
            selection = prompt_input(
                f"\nSelect device index (1-{len(scan_results)}) or 'q' to quit",
                "1"
            ).lower()

            if selection == 'q' or selection == 'quit':
                print("Goodbye!")
                return

            try:
                index = int(selection) - 1
                if index < 0 or index >= len(scan_results):
                    print("[!] Invalid index. Try again.")
                    continue
                break
            except ValueError:
                print("[!] Invalid input. Enter a number or 'q'.")
                continue

        target_ip, vehicle_info = scan_results[index]
        print(f"\n[Selected device: {target_ip} - VIN: {vehicle_info['vin']}]")

        # Step 3: Configure addresses
        print("\nDoIP Address Configuration:")
        source_address = prompt_int_hex("  Source address (hex)", "0x0E00")
        target_address = prompt_int_hex("  Target address (hex)", "0x1000")

        # Step 4: Connect
        session = DoIPSession(
            host=target_ip,
            port=DOIP_TCP_PORT,
            source_address=source_address,
            target_address=target_address,
            timeout=3.0,
        )

        print(f"\n[Connecting to {target_ip}:{DOIP_TCP_PORT}...]")
        try:
            session.connect()
            print(f"[✓] Connected successfully!")
            print(f"    Source Address: 0x{source_address:04X}")
            print(f"    Target Address: 0x{target_address:04X}")
            
            # Send Routing Activation to establish DoIP route
            print(f"\n[Activating DoIP routing...]")
            try:
                routing_payload = (
                    source_address.to_bytes(2, 'big') +  # Source address
                    b'\x00' +  # Activation type (0x00 = Default)
                    b'\x00\x00\x00\x00'  # Reserved
                )
                session.send_doip_raw(routing_payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)
                
                # Wait for routing activation response
                header, payload = session.recv_doip_message()
                if header and header.payload_type == DOIP_ROUTING_ACTIVATION_RESPONSE:
                    if len(payload) >= 9:
                        response_code = payload[4]
                        if response_code == 0x10:  # Success
                            print(f"[✓] Routing activated successfully!")
                        else:
                            print(f"[!] Routing activation response code: 0x{response_code:02X}")
                    else:
                        print(f"[✓] Routing activation response received")
                else:
                    print(f"[!] Unexpected response or timeout during routing activation")
            except Exception as e:
                print(f"[!] Warning: Routing activation failed: {e}")
                print(f"[!] Continuing anyway (some ECUs may not require routing activation)")
                
        except ConnectionError as e:
            print(f"[✗] Connection failed: {e}")
            return

        # Step 5: UDS command loop
        print("\n" + "=" * 60)
        print("UDS Command Mode")
        print("  Commands: 'quit'/'q' to exit, 'disconnect'/'d' to deactivate routing")
        print("=" * 60)

        while session.is_connected():
            uds_hex = prompt_input("\nUDS payload (hex)", "22F190")

            if uds_hex.lower() in ['q', 'quit', 'exit']:
                break
            
            # Handle disconnect command
            if uds_hex.lower() in ['d', 'disconnect']:
                print("\n[Deactivating DoIP routing...]")
                try:
                    # Send routing activation with deactivation type
                    deactivate_payload = (
                        session.source_address.to_bytes(2, 'big') +
                        b'\x01' +  # Activation type = 0x01 (Deactivate)
                        b'\x00\x00\x00\x00'  # Reserved
                    )
                    session.send_doip_raw(deactivate_payload, payload_type=DOIP_ROUTING_ACTIVATION_REQUEST)
                    print("[✓] Routing deactivation request sent")
                    
                    # Wait for response
                    header, payload = session.recv_doip_message()
                    if header and header.payload_type == DOIP_ROUTING_ACTIVATION_RESPONSE:
                        print("[✓] Routing deactivated successfully")
                    
                    # Close connection
                    session.disconnect()
                    print("[✓] Disconnected from gateway")
                    break
                    
                except Exception as e:
                    print(f"[!] Disconnect error: {e}")
                    session.disconnect()
                    break

            uds_payload = parse_hex(uds_hex)
            if not uds_payload:
                print("[!] Empty or invalid UDS payload. Try again.")
                continue

            print(f"\n[→] Sending UDS: {uds_payload.hex().upper()}")

            try:
                # Send diagnostic message
                session.send_diagnostic(uds_payload)
                print("[✓] Sent successfully. Waiting for response...")

                # Receive response
                response = session.recv_diagnostic_response()

                if response:
                    src_addr, tgt_addr, uds_response = response
                    print(f"\n[✓] Response received:")
                    print(f"    Source Address: 0x{src_addr:04X}")
                    print(f"    Target Address: 0x{tgt_addr:04X}")
                    print(f"    UDS Response:   {uds_response.hex().upper()}")

                    # Parse UDS response
                    if len(uds_response) > 0:
                        service_id = uds_response[0]
                        if service_id == 0x7F:
                            # Negative response
                            if len(uds_response) >= 3:
                                print(f"    [Negative Response]")
                                print(f"      Service: 0x{uds_response[1]:02X}")
                                print(f"      NRC: 0x{uds_response[2]:02X}")
                        else:
                            # Positive response
                            print(f"    [Positive Response - Service 0x{service_id:02X}]")
                else:
                    print("[!] No response received (timeout).")

            except ConnectionError as e:
                print(f"[✗] Connection error: {e}")
                break
            except OSError as e:
                print(f"[✗] Send/receive error: {e}")
                break

        # Cleanup
        if session and session.is_connected():
            session.disconnect()
            print("\n[✓] Disconnected.")
        print("\nGoodbye!")

    except KeyboardInterrupt:
        print("\n\n[Interrupted by user]")
        if session and session.is_connected():
            session.disconnect()
        sys.exit(0)


def cmd_scan(args):
    """Command: Scan for DoIP devices."""
    print("[Scanning for DoIP devices...]")
    results = scan_doip_devices(
        broadcast_ip=args.broadcast,
        bind_ip=args.bind_ip,
        timeout=args.timeout,
        retries=args.retries,
    )
    print_scan_results(results)


def cmd_connect(args):
    """Command: Connect to DoIP device and send UDS."""
    if args.uds:
        uds_payload = parse_hex(args.uds)
        if not uds_payload:
            print("Invalid UDS payload.")
            return

        print(f"[Connecting to {args.host}:{args.port}...]")

        try:
            with DoIPSession(
                host=args.host,
                port=args.port,
                source_address=args.source,
                target_address=args.target,
                timeout=args.timeout,
            ) as session:
                print(f"[✓] Connected.")
                print(f"[→] Sending UDS: {uds_payload.hex().upper()}")

                session.send_diagnostic(uds_payload)
                response = session.recv_diagnostic_response()

                if response:
                    src, tgt, uds_resp = response
                    print(f"[✓] Response: src=0x{src:04X} tgt=0x{tgt:04X} uds={uds_resp.hex().upper()}")
                else:
                    print("[!] No response (timeout).")

        except (ConnectionError, OSError) as e:
            print(f"[✗] Error: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="FDoIP - DoIP over Ethernet Testing Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Interactive mode (default)
    subparsers.add_parser("interactive", help="Interactive CLI (scan → connect → send UDS)")

    # Scan command
    scan_parser = subparsers.add_parser("scan", help="Scan for DoIP devices (UDP broadcast)")
    scan_parser.add_argument("--broadcast", default=DEFAULT_BROADCAST, help="Broadcast IP")
    scan_parser.add_argument("--bind-ip", default=None, help="Local IP to bind")
    scan_parser.add_argument("--timeout", type=float, default=DEFAULT_SCAN_TIMEOUT, help="Timeout per retry (seconds)")
    scan_parser.add_argument("--retries", type=int, default=DEFAULT_SCAN_RETRIES, help="Number of retries")

    # Connect command
    connect_parser = subparsers.add_parser("connect", help="Connect to device and send UDS")
    connect_parser.add_argument("host", help="Target IP address")
    connect_parser.add_argument("--port", type=int, default=DOIP_TCP_PORT, help="DoIP TCP port")
    connect_parser.add_argument("--source", type=lambda x: int(x, 16), default=0x0E00, help="Source address (hex)")
    connect_parser.add_argument("--target", type=lambda x: int(x, 16), default=0x1000, help="Target address (hex)")
    connect_parser.add_argument("--uds", help="UDS payload (hex, e.g., 22F190)")
    connect_parser.add_argument("--timeout", type=float, default=3.0, help="Socket timeout (seconds)")

    args = parser.parse_args()

    if args.command == "scan":
        cmd_scan(args)
    elif args.command == "connect":
        cmd_connect(args)
    elif args.command == "interactive" or args.command is None:
        interactive_cli()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()

if __name__ == "__main__":
    main()
