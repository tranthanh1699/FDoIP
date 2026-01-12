import time
import threading
import sys
from .scanner import NetworkScanner
from .client import DoIPClient
from .exceptions import DoIPError, TimeoutError

class InteractiveController:
    def __init__(self):
        self.client = None
        
        # Default Settings
        self.source_addr = 0x0E80
        self.target_addr = 0x1010
        self.activation_type = 0x00
        
    def _get_hex_input(self, prompt, default_val):
        while True:
            val_str = input(f"{prompt}: ").strip()
            if not val_str:
                return default_val
            try:
                # Try auto-detect (0x123)
                return int(val_str, 0)
            except ValueError:
                try:
                    # Try explicit hex (123)
                    return int(val_str, 16)
                except ValueError:
                    print("Invalid hex number. Try again (e.g. 0x0E80 or 0E80).")

    def start(self):
        print("\n=== FDoIP Interactive Mode ===")
        try:
            while True:
                self.main_menu()
        except KeyboardInterrupt:
            print("\nExiting...")
        finally:
            self.stop_session()

    def main_menu(self):
        print("\n--- Menu ---")
        print("1. Scan Network")
        print("2. Enter Target IP manually")
        print("q. Quit")
        
        choice = input("Select > ").strip().lower()
        
        if choice == '1':
            target_ip = self.scan_and_select()
            if target_ip:
                self.start_session(target_ip)
        elif choice == '2':
            target_ip = input("Enter Target IP: ").strip()
            if target_ip:
                self.start_session(target_ip)
        elif choice == 'q':
            sys.exit(0)
        else:
            print("Invalid value")

    def scan_and_select(self):
        scanner = NetworkScanner()
        print("\nScanning for active devices...")
        hosts = scanner.scan()
        
        if not hosts:
            print("No devices found.")
            return None
            
        print("\nFound devices:")
        for i, ip in enumerate(hosts):
            print(f"{i+1}. {ip}")
        print("0. Cancel")
        
        while True:
            sel = input("Select Device # > ").strip()
            if sel == '0': return None
            try:
                idx = int(sel) - 1
                if 0 <= idx < len(hosts):
                    return hosts[idx]
            except ValueError:
                pass
            print("Invalid selection.")

    def start_session(self, target_ip):
        print(f"\nConnecting to {target_ip}...")
        
        # Ask for addresses (or use defaults)
        self.source_addr = self._get_hex_input(f"Source Address [hex] ({hex(self.source_addr)})", self.source_addr)
        self.target_addr = self._get_hex_input(f"Target Address [hex] ({hex(self.target_addr)})", self.target_addr)
        
        # Ask for Auto TesterPresent
        ans = input("Enable Auto TesterPresent (Keep-Alive)? [Y/n]: ").strip().lower()
        enable_keep_alive = True
        if ans == 'n': enable_keep_alive = False
        
        self.client = DoIPClient(self.source_addr)
        
        try:
            self.client.connect(target_ip)
            self.client.request_activation(self.activation_type)
            
            # Start Keep-Alive Thread if enabled
            if enable_keep_alive:
                self.client.start_tester_present_thread()
            else:
                print("[System] Auto TesterPresent DISABLED (TCP Alive Check will still be handled)")
            
            self.uds_loop()
            
        except Exception as e:
            print(f"Connection Error: {e}")
        finally:
            self.stop_session()

    def stop_session(self):
        if self.client:
            self.client.stop_tester_present_thread()
            self.client.disconnect()
            self.client = None
        print("\nSession Ended.")

    def uds_loop(self):
        print("\n--- UDS Session Active ---")
        print("Enter UDS data (hex) to send. Type 'exit' or 'back' to return.")
        
        while True:
            cmd = input(f"UDS [{hex(self.target_addr)}] > ").strip().replace(" ", "")
            if cmd.lower() in ['exit', 'back', 'q']:
                break
                
            if not cmd: continue
            
            try:
                data = bytes.fromhex(cmd)
                self.client.send_diagnostic(self.target_addr, data)
                
                print("Waiting for response...")
                resp = self.client.wait_for_diagnostic_response(timeout=3.0)
                print(f"Response: {resp.hex().upper()}")
                
            except TimeoutError:
                print("Timeout: No response received.")
            except ValueError:
                print("Invalid hex string.")
            except Exception as e:
                print(f"Error: {e}")
                # If connection died, break
                if self.client and not self.client.connection.is_connected:
                    break
