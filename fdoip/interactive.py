import time
import threading
import sys
from .scanner import NetworkScanner
from .client import DoIPClient
from .exceptions import DoIPError, TimeoutError

class InteractiveController:
    def __init__(self):
        self.client = None
        self.stop_event = threading.Event()
        self.keep_alive_thread = None
        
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
        
        self.client = DoIPClient(self.source_addr)
        
        try:
            self.client.connect(target_ip)
            self.client.request_activation(self.activation_type)
            
            # Start Keep-Alive Thread
            self.start_keep_alive()
            
            self.uds_loop()
            
        except Exception as e:
            print(f"Connection Error: {e}")
        finally:
            self.stop_session()

    def start_keep_alive(self):
        self.stop_event.clear()
        self.keep_alive_thread = threading.Thread(target=self._keep_alive_worker, daemon=True)
        self.keep_alive_thread.start()
        print("[System] Keep-Alive Thread Started (TesterPreset 3E 80 every 2s)")

    def _keep_alive_worker(self):
        """Sends Tester Present (0x3E 0x80) every 2 seconds to maintain session."""
        while not self.stop_event.is_set():
            time.sleep(2)
            if self.stop_event.is_set(): break
            
            try:
                # 3E 80 = Tester Present, Suppress Positive Response
                # We use raw send to avoid printing logs in the main console excessively
                # But using client.send_diagnostic is safer for state.
                # We'll suppress print in client if we could, but for now we just send.
                # To avoid cluttering the user request loop, we might want to be quiet.
                
                # We manually construct the message to avoid the print in client.send_diagnostic
                # Or just accept the print. The user asked for it. 
                # Let's try to be quiet.
                
                # Check if we can send
                if self.client and self.client.connection and self.client.connection.is_connected:
                    data = b'\x3E\x80'
                    # We can use send_diagnostic but it prints. 
                    # Let's bypass the print by calling transport directly? 
                    # No, correct way is to use the client. 
                    # We'll live with the print or maybe the user wants to see it?
                    # Usually verbose logs are annoying.
                    
                    # Hack: Direct send to avoid log
                    from .protocol import DiagnosticMessage
                    msg = DiagnosticMessage(self.source_addr, self.target_addr, data)
                    self.client.connection.send(msg.to_bytes())
                    # print(".", end="", flush=True) # Heartbeat indicator?
            except Exception:
                break

    def stop_session(self):
        self.stop_event.set()
        if self.keep_alive_thread:
            self.keep_alive_thread.join(timeout=1.0)
            self.keep_alive_thread = None
            
        if self.client:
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
