# main.py
import argparse
import socket
import time

from fdoip import DoIPHeader, EthernetLayer, IPv4Layer, UDPLayer, DoIPLayer, UDSLayer, UDSMessage
from fdoip.utils import bytes_to_ip, bytes_to_mac

from ui.main_window import run as run_ui
import socket

def parse_hex(value):
    cleaned = value.replace(" ", "").replace("0x", "").replace("0X", "")
    if not cleaned:
        return b""
    return bytes.fromhex(cleaned)


def build_layers(args):
    eth = EthernetLayer(args.src_mac, args.dst_mac)
    ip = IPv4Layer(eth, args.src_ip, args.dst_ip)
    udp = UDPLayer(ip, args.src_port, args.dst_port)
    doip = DoIPLayer(udp)
    uds = UDSLayer(doip)
    return uds


def print_parsed(uds_msg):
    doip_msg = uds_msg.doip
    udp_pkt = doip_msg.udp
    ip_pkt = udp_pkt.ip
    eth_frame = ip_pkt.eth

    eth_header = eth_frame.header
    ip_header = ip_pkt.header
    udp_header = udp_pkt.header
    doip_header = doip_msg.header

    print("Parsed layers:")
    print(
        f" Ethernet: src={bytes_to_mac(eth_header.src_mac)} "
        f"dst={bytes_to_mac(eth_header.dst_mac)} ethertype=0x{eth_header.ethertype:04X}"
    )
    print(
        f" IPv4: src={bytes_to_ip(ip_header.src_ip)} dst={bytes_to_ip(ip_header.dst_ip)} "
        f"protocol={ip_header.protocol} ttl={ip_header.ttl}"
    )
    print(
        f" UDP: src_port={udp_header.src_port} dst_port={udp_header.dst_port} "
        f"length={udp_header.length}"
    )
    print(
        f" DoIP: version=0x{doip_header.protocol_version:02X} "
        f"type=0x{doip_header.payload_type:04X} length={doip_header.payload_length}"
    )
    print(
        f" UDS: service_id=0x{uds_msg.service_id:02X} data={uds_msg.data.hex().upper()}"
    )


DOIP_UDP_PORT = 13400
DOIP_TCP_PORT = 13400
DOIP_VID_REQUEST = 0x0001
DOIP_VID_RESPONSE = 0x0004
DOIP_DIAGNOSTIC_MESSAGE = 0x8001
DEFAULT_BROADCAST = "255.255.255.255"
DEFAULT_SCAN_TIMEOUT = 20.0
DEFAULT_SCAN_RETRIES = 2


def build_vid_request():
    header = DoIPHeader(payload_type=DOIP_VID_REQUEST)
    return header.build(0)


def parse_vehicle_id_payload(payload):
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


def scan_doip(broadcast_ip, bind_ip, timeout, retries):
    results = {}
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.settimeout(0.2)
        try:
            sock.bind((bind_ip or "", DOIP_UDP_PORT))
        except OSError:
            sock.bind((bind_ip or "", 0))

        request = build_vid_request()
        for _ in range(retries):
            sock.sendto(request, (broadcast_ip, DOIP_UDP_PORT))
            end = time.time() + timeout
            while time.time() < end:
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    break
                except OSError:
                    break

                ip = addr[0]
                try:
                    header, payload = DoIPHeader.parse(data)
                except ValueError:
                    continue
                results[ip] = (header, payload)
    finally:
        sock.close()
    return results


def cmd_scan(args):
    results = scan_doip(args.broadcast, args.bind_ip, args.timeout, args.retries)
    if not results:
        print("No DoIP responses received.")
        return []

    print(f"Found {len(results)} device(s):")
    ordered = list(results.items())
    for i, (ip, (header, payload)) in enumerate(ordered, start=1):
        info = parse_vehicle_id_payload(payload)
        if info and header.payload_type in (DOIP_VID_RESPONSE,):
            print(
                f"{i}. IP={ip} VIN={info['vin']} "
                f"LA=0x{info['logical_addr']:04X} EID={info['eid']} "
                f"GID={info['gid']} FA=0x{info['further_action']:02X}"
            )
        else:
            print(f"{i}. IP={ip} DoIPType=0x{header.payload_type:04X} Len={len(payload)}")
    return ordered


def cmd_connect(args, results):
    if not results:
        print("No targets available to connect.")
        return

    if args.select is not None:
        index = args.select - 1
        if index < 0 or index >= len(results):
            print("Invalid selection index.")
            return
        target_ip = results[index][0]
    else:
        target_ip = results[0][0]

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(args.connect_timeout)
        sock.connect((target_ip, DOIP_TCP_PORT))
        print(f"TCP connected to {target_ip}:{DOIP_TCP_PORT}")
    except OSError as exc:
        print(f"TCP connection failed: {exc}")
    finally:
        sock.close()


def cmd_test_frame(args):
    uds = build_layers(args)

    payload = parse_hex(args.uds)
    if not payload:
        payload = bytes.fromhex("22F190")

    uds_msg = UDSMessage(payload[0], payload[1:])
    frame = uds.send(uds_msg)

    print(f"Raw Ethernet frame ({len(frame)} bytes): {frame.hex().upper()}")

    parsed = uds.parse(frame)
    print_parsed(parsed)


def recv_exact(sock, size, timeout):
    sock.settimeout(timeout)
    data = b""
    while len(data) < size:
        try:
            chunk = sock.recv(size - len(data))
        except socket.timeout:
            break
        if not chunk:
            break
        data += chunk
    return data


def build_diagnostic_payload(source_address, target_address, uds_payload):
    return source_address.to_bytes(2, "big") + target_address.to_bytes(2, "big") + uds_payload


def send_diagnostic_tcp(sock, source_address, target_address, uds_payload):
    payload = build_diagnostic_payload(source_address, target_address, uds_payload)
    header = DoIPHeader(payload_type=DOIP_DIAGNOSTIC_MESSAGE)
    message = header.build(len(payload)) + payload
    sock.sendall(message)


def recv_doip_message(sock, timeout):
    header_bytes = recv_exact(sock, 8, timeout)
    if len(header_bytes) < 8:
        return None, None
    header, _ = DoIPHeader.parse(header_bytes + b"")
    payload = recv_exact(sock, header.payload_length, timeout)
    if len(payload) < header.payload_length:
        return header, payload
    return header, payload


def parse_diag_payload(payload):
    if len(payload) < 4:
        return None
    src = int.from_bytes(payload[0:2], "big")
    dst = int.from_bytes(payload[2:4], "big")
    uds = payload[4:]
    return src, dst, uds


def prompt_default(text, default):
    value = input(f"{text} [{default}]: ").strip()
    return value or default


def prompt_int_hex(text, default_hex):
    raw = prompt_default(text, default_hex)
    return int(raw, 16)


def interactive_menu():
    results = []
    tcp_sock = None
    target_ip = None
    source_address = None
    target_address = None

    while True:
        print("")
        print("Menu:")
        print(" 1) Scan DoIP (UDP broadcast)")
        print(" 2) Connect TCP to device")
        print(" 3) Send UDS over TCP")
        print(" 4) Close TCP connection")
        print(" 5) Quit")

        choice = input("Select option: ").strip()
        if choice == "1":
            results = scan_doip(
                DEFAULT_BROADCAST,
                None,
                DEFAULT_SCAN_TIMEOUT,
                DEFAULT_SCAN_RETRIES,
            )
            if not results:
                print("No DoIP responses received.")
                continue
            ordered = list(results.items())
            print(f"Found {len(ordered)} device(s):")
            for i, (ip, (header, payload)) in enumerate(ordered, start=1):
                info = parse_vehicle_id_payload(payload)
                if info and header.payload_type in (DOIP_VID_RESPONSE,):
                    print(
                        f"{i}. IP={ip} VIN={info['vin']} "
                        f"LA=0x{info['logical_addr']:04X} EID={info['eid']} "
                        f"GID={info['gid']} FA=0x{info['further_action']:02X}"
                    )
                else:
                    print(f"{i}. IP={ip} DoIPType=0x{header.payload_type:04X} Len={len(payload)}")
            use_connect = prompt_default("Connect now? (y/N)", "N").lower().startswith("y")
            if use_connect:
                choice = "2"
        if choice == "2":
            if not results:
                print("No scan results. Run scan first.")
                continue
            ordered = list(results.items())
            index = int(prompt_default("Select index", "1")) - 1
            if index < 0 or index >= len(ordered):
                print("Invalid selection index.")
                continue
            target_ip = ordered[index][0]
            if tcp_sock:
                tcp_sock.close()
                tcp_sock = None
            tcp_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                tcp_sock.settimeout(2.0)
                tcp_sock.connect((target_ip, DOIP_TCP_PORT))
                print(f"TCP connected to {target_ip}:{DOIP_TCP_PORT}")
            except OSError as exc:
                print(f"TCP connection failed: {exc}")
                tcp_sock.close()
                tcp_sock = None
                continue
            source_address = prompt_int_hex("Source address (hex)", "0x0E00")
            target_address = prompt_int_hex("Target address (hex)", "0x1000")
            send_now = prompt_default("Send UDS now? (y/N)", "N").lower().startswith("y")
            if send_now:
                choice = "3"
        if choice == "3":
            if not tcp_sock:
                print("No TCP connection. Connect first.")
                continue
            uds_hex = prompt_default("UDS payload hex", "22F190")
            uds_payload = parse_hex(uds_hex)
            if not uds_payload:
                print("Empty UDS payload.")
                continue
            if source_address is None:
                source_address = prompt_int_hex("Source address (hex)", "0x0E00")
            if target_address is None:
                target_address = prompt_int_hex("Target address (hex)", "0x1000")
            try:
                send_diagnostic_tcp(tcp_sock, source_address, target_address, uds_payload)
                print("UDS sent. Waiting for response...")
                header, payload = recv_doip_message(tcp_sock, 2.0)
                if not header:
                    print("No response.")
                else:
                    if header.payload_type == DOIP_DIAGNOSTIC_MESSAGE:
                        parsed = parse_diag_payload(payload or b"")
                        if parsed:
                            src, dst, uds = parsed
                            print(
                                "DoIP Diagnostic Response: "
                                f"src=0x{src:04X} dst=0x{dst:04X} uds={uds.hex().upper()}"
                            )
                        else:
                            print(f"DoIP Diagnostic Response: {payload.hex().upper()}")
                    else:
                        print(
                            f"DoIP Response type=0x{header.payload_type:04X} "
                            f"payload={payload.hex().upper()}"
                        )
            except OSError as exc:
                print(f"Send/receive failed: {exc}")
        if choice == "4":
            if tcp_sock:
                tcp_sock.close()
                tcp_sock = None
                print("TCP connection closed.")
            else:
                print("No TCP connection to close.")
        if choice == "5":
            if tcp_sock:
                tcp_sock.close()
            break
        if choice not in {"1", "2", "3", "4", "5"}:
            print("Unknown option.")


def main():
    parser = argparse.ArgumentParser(description="FDoIP - DoIP over Ethernet test")
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    test_parser = subparsers.add_parser("test_frame", help="Build and parse a DoIP Ethernet frame")
    test_parser.add_argument("--src-mac", default="00:11:22:33:44:55")
    test_parser.add_argument("--dst-mac", default="AA:BB:CC:DD:EE:FF")
    test_parser.add_argument("--src-ip", default="192.168.0.10")
    test_parser.add_argument("--dst-ip", default="192.168.0.20")
    test_parser.add_argument("--src-port", type=int, default=13400)
    test_parser.add_argument("--dst-port", type=int, default=13400)
    test_parser.add_argument("--uds", default="22F190", help="UDS payload hex (e.g., 22F190)")

    scan_parser = subparsers.add_parser("scan", help="DoIP vehicle identification scan (UDP broadcast)")
    scan_parser.add_argument("--broadcast", default="255.255.255.255")
    scan_parser.add_argument("--bind-ip", default=None, help="Local IP to bind")
    scan_parser.add_argument("--timeout", type=float, default=1.0)
    scan_parser.add_argument("--retries", type=int, default=2)
    scan_parser.add_argument("--connect", action="store_true", help="Connect via TCP to a discovered device")
    scan_parser.add_argument("--select", type=int, default=None, help="Index from scan list (1-based)")
    scan_parser.add_argument("--connect-timeout", type=float, default=2.0)

    subparsers.add_parser("interactive", help="Interactive scan/connect/send loop")

    args = parser.parse_args()

    if args.command == "test_frame":
        cmd_test_frame(args)
    elif args.command == "scan":
        results = cmd_scan(args)
        if args.connect:
            cmd_connect(args, results)
    elif args.command == "interactive":
        interactive_menu()
    else:
        parser.print_help()


if __name__ == "__main__":
    # main()
    run_ui()
