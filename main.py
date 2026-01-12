#!/usr/bin/env python3
"""
FDoIP CLI Tool - Interactive DoIP Testing Interface
"""
import argparse
import sys
import logging

from fdoip import (
    DoIPSession, 
    scan_devices, 
    constants,
    DiagnosticNackError,
    RoutingActivationError,
    DoIPProtocolError,
    InvalidAddressError,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    datefmt='%H:%M:%S'
)

from ui.main_window import run as run_ui
import socket

def parse_hex(hex_string):
    """Convert hex string to bytes."""
    cleaned = hex_string.replace(" ", "").replace("0x", "").replace("0X", "")
    try:
        return bytes.fromhex(cleaned)
    except ValueError:
        return None


def print_devices(devices):
    """Display scan results in table format."""
    if not devices:
        print("No devices found.")
        return
    
    print(f"\nFound {len(devices)} device(s):\n")
    print(f"{'#':<3} {'IP Address':<16} {'VIN':<18} {'Logical Addr':<14} {'EID':<14} {'GID'}")
    print("-" * 90)
    
    for i, (ip, info) in enumerate(devices, 1):
        print(f"{i:<3} {ip:<16} {info['vin']:<18} 0x{info['logical_addr']:04X}{' '*10} "
              f"{info['eid']:<14} {info['gid']}")
    print()


def get_input(prompt, default=None):
    """Get user input with optional default."""
    if default:
        user_input = input(f"{prompt} [{default}]: ").strip()
        return user_input if user_input else default
    return input(f"{prompt}: ").strip()


def get_hex_input(prompt, default):
    """Get hex integer input from user."""
    value = get_input(prompt, default)
    try:
        return int(value, 16)
    except ValueError:
        print(f"Invalid hex, using default: {default}")
        return int(default, 16)


def interactive_mode():
    """Interactive CLI workflow: scan → select → connect → send UDS."""
    print("=" * 60)
    print("FDoIP - Interactive DoIP CLI")
    print("=" * 60)
    
    session = None
    
    try:
        # 1. Scan for devices
        print("\n[1] Scanning for DoIP devices...")
        devices = scan_devices()
        print_devices(devices)
        
        if not devices:
            print("No devices found. Exiting.")
            return
        
        # 2. Select device
        while True:
            choice = get_input(f"\nSelect device (1-{len(devices)}) or 'q' to quit", "1")
            
            if choice.lower() in ['q', 'quit']:
                print("Goodbye!")
                return
            
            try:
                index = int(choice) - 1
                if 0 <= index < len(devices):
                    break
                print("Invalid selection.")
            except ValueError:
                print("Please enter a number or 'q'.")
        
        ip, info = devices[index]
        print(f"\n[2] Selected: {ip} (VIN: {info['vin']})")
        
        # 3. Configure addresses
        print("\n[3] DoIP Configuration:")
        src_addr = get_hex_input("    Source address (hex)", "0x0E00")
        tgt_addr = get_hex_input("    Target address (hex)", "0x1000")
        
        # 4. Connect
        print(f"\n[4] Connecting to {ip}...")
        
        try:
            session = DoIPSession(
                host=ip,
                source_address=src_addr,
                target_address=tgt_addr
            )
        except Exception as e:
            print(f"    ✗ Configuration error: {e}")
            return
        
        try:
            session.connect()
            print("    ✓ TCP connected")
        except ConnectionError as e:
            print(f"    ✗ Connection failed: {e}")
            return
        
        try:
            if not session.activate_routing():
                print("    ✗ Routing activation failed")
                session.disconnect()
                return
            print("    ✓ Routing activated")
        except Exception as e:
            print(f"    ✗ Routing activation error: {e}")
            session.disconnect()
            return
        print(f"    Source: 0x{src_addr:04X}, Target: 0x{tgt_addr:04X}")
        
        # 5. UDS command loop
        print("\n[5] UDS Command Mode (type 'q' to quit, 'd' to disconnect)")
        print("=" * 60)
        
        while session.is_connected():
            uds_hex = get_input("\nUDS command (hex)", "22F190")
            
            if uds_hex.lower() in ['q', 'quit']:
                break
            
            if uds_hex.lower() in ['d', 'disconnect']:
                print("Disconnecting...")
                session.deactivate_routing()
                session.disconnect()
                print("✓ Disconnected")
                break
            
            uds_bytes = parse_hex(uds_hex)
            if not uds_bytes:
                print("Invalid hex format")
                continue
            
            print(f"→ Sending: {uds_bytes.hex().upper()}")
            
            try:
                session.send_diagnostic(uds_bytes)
                response = session.recv_diagnostic_response()
                
                if response:
                    src, tgt, data = response
                    print(f"✓ Response: {data.hex().upper()}")
                    print(f"  From: 0x{src:04X} → To: 0x{tgt:04X}")
                    
                    # Parse response type
                    if data[0] == 0x7F and len(data) >= 3:
                        print(f"  ✗ Negative Response (NRC: 0x{data[2]:02X})")
                    else:
                        print(f"  ✓ Positive Response (Service: 0x{data[0]:02X})")
                else:
                    print("✗ Timeout - no response")
            
            except DiagnosticNackError as e:
                # ECU rejected the diagnostic message at DoIP level
                print(f"✗ DoIP NACK: {e}")
                print(f"  NACK Code: 0x{e.nack_code:02X}")
                print(f"  Source: 0x{e.src_addr:04X}, Target: 0x{e.tgt_addr:04X}")
                print("  Hint: Check target address or network configuration")
                # Continue loop - don't disconnect
                continue
            
            except RoutingActivationError as e:
                # Routing deactivated unexpectedly
                print(f"✗ Routing Error: {e}")
                print(f"  Response Code: 0x{e.response_code:02X}")
                print("  Try reconnecting...")
                break
            
            except DoIPProtocolError as e:
                # Other DoIP protocol errors (Generic NACK, etc.)
                print(f"✗ DoIP Protocol Error: {e}")
                if e.nack_code:
                    print(f"  NACK Code: 0x{e.nack_code:02X}")
                print("  Continuing...")
                continue
            
            except (ConnectionError, OSError) as e:
                print(f"✗ Connection Error: {e}")
                print("  Connection lost - exiting command loop")
                break
            
            except KeyboardInterrupt:
                print("\n✗ Interrupted by user")
                break
            
            except Exception as e:
                # Catch-all for unexpected errors
                print(f"✗ Unexpected error: {e}")
                print(f"  Type: {type(e).__name__}")
                print("  Continuing...")
                continue
        
        # Cleanup
        if session and session.is_connected():
            session.disconnect()
            print("\n✓ Disconnected")
        
        print("\nGoodbye!")
    
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        if session and session.is_connected():
            session.disconnect()


def scan_mode(args):
    """Scan mode: find DoIP devices on network."""
    print("Scanning for DoIP devices...")
    devices = scan_devices(timeout=args.timeout, broadcast_ip=args.broadcast)
    print_devices(devices)


def connect_mode(args):
    """Connect mode: send single UDS command."""
    if not args.uds:
        print("Error: --uds parameter required")
        return
    
    uds_bytes = parse_hex(args.uds)
    if not uds_bytes:
        print("Error: Invalid UDS hex format")
        return
    
    print(f"Connecting to {args.host}:{args.port}...")
    
    try:
        session = DoIPSession(
            host=args.host,
            port=args.port,
            source_address=args.source,
            target_address=args.target,
            timeout=args.timeout
        )
        
        session.connect()
        session.activate_routing()
        
        print(f"✓ Connected (src: 0x{args.source:04X}, tgt: 0x{args.target:04X})")
        print(f"→ Sending: {uds_bytes.hex().upper()}")
        
        session.send_diagnostic(uds_bytes)
        response = session.recv_diagnostic_response()
        
        if response:
            src, tgt, data = response
            print(f"✓ Response: {data.hex().upper()}")
        else:
            print("✗ Timeout")
        
        session.disconnect()
    
    except (ConnectionError, OSError) as e:
        print(f"✗ Error: {e}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="FDoIP - DoIP over Ethernet CLI Tool",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    subparsers = parser.add_subparsers(dest="command")
    
    # Interactive mode (default)
    subparsers.add_parser("interactive", help="Interactive mode (scan → connect → UDS loop)")
    
    # Scan mode
    scan_parser = subparsers.add_parser("scan", help="Scan for DoIP devices")
    scan_parser.add_argument("--broadcast", default=constants.DEFAULT_BROADCAST_ADDRESS,
                           help="Broadcast IP address")
    scan_parser.add_argument("--timeout", type=float, default=constants.DEFAULT_SCAN_TIMEOUT,
                           help="Scan timeout (seconds)")
    
    # Connect mode
    connect_parser = subparsers.add_parser("connect", help="Connect and send single UDS command")
    connect_parser.add_argument("host", help="Target IP address")
    connect_parser.add_argument("--port", type=int, default=constants.DOIP_TCP_PORT,
                              help="DoIP TCP port")
    connect_parser.add_argument("--source", type=lambda x: int(x, 16), default=0x0E00,
                              help="Source address (hex)")
    connect_parser.add_argument("--target", type=lambda x: int(x, 16), default=0x1000,
                              help="Target address (hex)")
    connect_parser.add_argument("--uds", help="UDS payload (hex, e.g., 22F190)")
    connect_parser.add_argument("--timeout", type=float, default=constants.DEFAULT_TCP_TIMEOUT,
                              help="Socket timeout (seconds)")
    
    args = parser.parse_args()
    
    # Route to appropriate mode
    if args.command == "scan":
        scan_mode(args)
    elif args.command == "connect":
        connect_mode(args)
    else:
        interactive_mode()


if __name__ == "__main__":
    # main()
    run_ui()
