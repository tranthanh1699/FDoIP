"""Main window for DoIP UDS Diagnostic Tool."""

import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional, List
from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QThread
from PyQt6.QtGui import QTextCursor, QColor

from .ui_mainwindow import Ui_MainWindow
import os
import json

from utils.logger import get_logger
from utils.config import DATA_DIR, SECA_TOOL_DIR

from fdoip import (
    scan_devices,
    DoIPSession,
    DiagnosticNackError,
    RoutingActivationError,
    DoIPProtocolError,
    InvalidAddressError,
)

@dataclass
class uiData_Config:
    interface  : str
    source_ip  : str
    source_port: int
    target_ip  : str
    target_port: int
    source_addr: int
    target_addr: int
    mac_address: str

@dataclass
class uiData_udsMessage:
    uds_message     : bytes
    uds_message_text: str

@dataclass
class uiData        : 
    config        : uiData_Config
    uds_message   : uiData_udsMessage
    log           : str
    is_connected  : bool
    interface_list: List[str]




logger = get_logger(__name__)

class MainWindow(QMainWindow):
    """Main application window for DoIP UDS testing."""
    
    # Signals for communication
    connect_requested = pyqtSignal(uiData_Config)
    send_requested    = pyqtSignal(bytes)
    
    CONFIG_FILE = os.path.join(DATA_DIR, "fdoip_config.json")
    
    def __init__(self):
        """Initialize main window."""
        super().__init__()
        
        # Setup UI from designer file
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        
        # Connection state
        self.is_connected = False
        self.doip_session: Optional[DoIPSession] = None
        self.worker_thread: Optional[WorkerThread] = None
        self.scanned_devices: Dict[str, dict] = {}  # Store scan results: {display_name: device_info}
        
        # Initialize UI components
        self._init_ui()
        
        # Connect signals
        self._connect_signals()

        # Load config from file if exists
        self.load_config_from_file()
        
    def _init_ui(self):
        """Initialize UI components."""
        # Set default values (will be overwritten by config file if exists)
        self.ui.lineEdit_source_port.setText("13400")
        self.ui.lineEdit_target_port.setText("13400")
        self.ui.lineEdit_source_addr.setText("0x0E80")
        self.ui.lineEdit_target_addr.setText("0x1234")
        
        # Disable send button initially
        self.ui.pushButton_send.setEnabled(False)
        
        # Add status
        self.statusBar().showMessage("Ready")

    def _on_test_clicked(self):
        """
        Call external exe with 4 hex args, capture output, and log result.
        """
        import subprocess
        exe_path = os.path.join(SECA_TOOL_DIR, "key_caculator.exe")
        hex_args = ["0x11", "0x22", "0x33", "0x44"]
        try:
            # Run the exe, pass args as command line input
            proc = subprocess.Popen(
                [exe_path],
                stdin  = subprocess.PIPE,
                stdout = subprocess.PIPE,
                stderr = subprocess.PIPE,
                text   = True
            )
            # Join args with space/newline as required by your exe
            input_str = ' '.join(hex_args) + "\n"
            out, err = proc.communicate(input=input_str, timeout=10)
            
            if proc.returncode != 0:
                self.log_message(f"EXE error: {err.strip()}", "ERROR")
            else:
                self.log_message(f"EXE output: {out.strip()}", "INFO")
        except Exception as e:
            self.log_message(f"Failed to run exe: {e}", "ERROR")
        
    def _connect_signals(self):
        """Connect UI signals to slots."""
        self.ui.pushButton_scan.clicked.connect(self.on_scan_clicked)
        self.ui.pushButton_connect.clicked.connect(self.on_connect_clicked)
        self.ui.pushButton_send.clicked.connect(self.on_send_clicked)
        self.ui.pushButton_clear.clicked.connect(self.on_clear_clicked)
        
        # Menu actions
        self.ui.actionSave_Log.triggered.connect(self.on_save_log)
        self.ui.actionExit.triggered.connect(self.close)
        self.ui.actionAbout.triggered.connect(self.on_about)
        
        # Test button
        self.ui.pushButton_test.clicked.connect(self._on_test_clicked)
        
        # Device selection
        self.ui.comboBox_interface.currentTextChanged.connect(self.on_device_selected)

    def on_scan_clicked(self):
        """Handle scan button click."""
        self.log_message("Scanning for DoIP devices...", "INFO")
        self.ui.pushButton_scan.setEnabled(False)

        self.worker_thread = WorkerThread(scan_devices)
        self.worker_thread.finished.connect(self._on_scan_finished)
        self.worker_thread.start()
    
    def _on_scan_finished(self, devices):
        """Handle scan results."""
        self.ui.pushButton_scan.setEnabled(True)
        
        if not devices:
            self.log_warning("No DoIP devices found")
            return
        
        self.log_message(f"Found {len(devices)} device(s)", "INFO")
        
        # Clear previous results
        self.scanned_devices.clear()
        self.ui.comboBox_interface.clear()
        
        # Add placeholder
        self.ui.comboBox_interface.addItem("-- Select Device --")
        
        # Process each device
        for ip, info in devices:
            # Create display name
            vin = info.get('vin', 'Unknown')
            logical_addr = info.get('logical_address', 0)
            display_name = f"{ip} - VIN:{vin} - Addr:0x{logical_addr:04X}"
            
            # Store device info
            self.scanned_devices[display_name] = {
                'ip': ip,
                'port': 13400,  # Default DoIP port
                'logical_address': logical_addr,
                'vin': vin,
                'eid': info.get('eid', ''),
                'gid': info.get('gid', '')
            }
            
            # Add to combobox
            self.ui.comboBox_interface.addItem(display_name)
            
            # Log device info
            self.log_message(f"  └─ {ip}: VIN={vin}, LogAddr=0x{logical_addr:04X}", "INFO")
    
    def on_device_selected(self, device_name: str):
        """Handle device selection from combobox."""
        if device_name == "-- Select Device --" or device_name not in self.scanned_devices:
            return
        
        device = self.scanned_devices[device_name]
        
        # Auto-fill connection info
        self.ui.lineEdit_target_ip.setText(device['ip'])
        self.ui.lineEdit_target_port.setText(str(device['port']))
        self.ui.lineEdit_target_addr.setText(f"0x{device['logical_address']:04X}")
        
        self.log_message(f"Selected device: {device['vin']} at {device['ip']}", "INFO")
        
    def on_connect_clicked(self):
        """Handle connect button click."""
        if self.is_connected:
            # Disconnect
            self.disconnect_device()
        else:
            # Connect
            try:
                config = self.get_config()
                
                # Disable connect button during connection
                self.ui.pushButton_connect.setEnabled(False)
                self.log_message(f"Connecting to {config.target_ip}:{config.target_port}...", "INFO")
                
                # Save config
                self.save_config_to_file(config)
                
                # Create and run connection in worker thread
                self.worker_thread = WorkerThread(self._connect_doip, config)
                self.worker_thread.finished.connect(self._on_connect_finished)
                self.worker_thread.start()
                
            except ValueError as e:
                self.log_error(f"Configuration error: {e}")
                self.ui.pushButton_connect.setEnabled(True)

    def save_config_to_file(self, config: uiData_Config):
        """
        Save config to a JSON file in user's home directory.
        """
        try:
            # Convert dataclass to dict if needed
            if hasattr(config, "__dict__"):
                config_dict = config.__dict__
            else:
                config_dict = dict(config)
            with open(self.CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(config_dict, f, indent=2)
            self.log_message(f"Config saved to {self.CONFIG_FILE}", "INFO")
        except Exception as e:
            self.log_message(f"Failed to save config: {e}", "ERROR")

    def load_config_from_file(self):
        """
        Load config from JSON file if exists and set UI fields.
        """
        if not os.path.exists(self.CONFIG_FILE):
            return
        try:
            with open(self.CONFIG_FILE, "r", encoding="utf-8") as f:
                config = json.load(f)
            # Set UI fields if present in config
            self.ui.lineEdit_source_ip.setText(config.get("source_ip", ""))
            self.ui.lineEdit_source_port.setText(str(config.get("source_port", "13400")))
            self.ui.lineEdit_target_ip.setText(config.get("target_ip", ""))
            self.ui.lineEdit_target_port.setText(str(config.get("target_port", "13400")))
            self.ui.lineEdit_source_addr.setText(hex(config.get("source_addr", 0x0E80)))
            self.ui.lineEdit_target_addr.setText(hex(config.get("target_addr", 0x1234)))
            self.ui.lineEdit_mac.setText(config.get("mac_address", ""))
            # Set interface if present
            interface = config.get("interface", None)
            if interface:
                idx = self.ui.comboBox_interface.findText(interface)
                if idx >= 0:
                    self.ui.comboBox_interface.setCurrentIndex(idx)
        except Exception as e:
            self.log_message(f"Failed to load config: {e}", "ERROR")
                
    def on_send_clicked(self):
        """Handle send button click."""
        if not self.is_connected or not self.doip_session:
            self.log_error("Not connected to device")
            return
            
        try:
            uds_msg = self.get_uds_message()
            
            # Log sending message
            hex_str = ' '.join(f'{b:02X}' for b in uds_msg.uds_message)
            self.log_message(f"TX: {hex_str}", "SEND")
            
            # Disable send button during transmission
            self.ui.pushButton_send.setEnabled(False)
            
            # Send in worker thread
            self.worker_thread = WorkerThread(self._send_uds, uds_msg.uds_message)
            self.worker_thread.finished.connect(self._on_send_finished)
            self.worker_thread.start()
            
        except ValueError as e:
            self.log_error(f"Invalid UDS message: {e}")
            
    def on_clear_clicked(self):
        """Handle clear button click."""
        self.ui.textEdit_log.clear()
        self.log_message("Log cleared.", "INFO")
        
    def on_save_log(self):
        """Save log to file."""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save Log", "", "Text Files (*.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.ui.textEdit_log.toPlainText())
                self.log_message(f"Log saved to {filename}", "INFO")
            except Exception as e:
                QMessageBox.critical(self, "Error", f"Failed to save log: {str(e)}")
                
    def on_about(self):
        """Show about dialog."""
        QMessageBox.about(
            self,
            "About DoIP UDS Diagnostic Tool",
            "DoIP UDS Diagnostic Tool v1.0\n\n"
            "A tool for testing UDS services over DoIP (Diagnostics over IP) ethernet.\n\n"
            "Features:\n"
            "- Network scanning\n"
            "- DoIP connection management\n"
            "- UDS message send/receive\n"
            "- Communication logging"
        )

    def get_config(self) -> uiData_Config:
        """
        Get configuration from UI.
        
        Returns:
            dict: Configuration dictionary containing:
                - interface: Network interface name
                - source_ip: Source IP address
                - source_port: Source port number
                - target_ip: Target IP address
                - target_port: Target port number
                - source_addr: DoIP source address
                - target_addr: DoIP target address
                - mac_address: MAC address
                
        Raises:
            ValueError: If required fields are empty or invalid
        """
        config = {}
        
        # Network interface
        config['interface'] = self.ui.comboBox_interface.currentText()
        
        # Source IP and port
        config['source_ip'] = self.ui.lineEdit_source_ip.text().strip()
        if not config['source_ip']:
            raise ValueError("Source IP is required")
            
        source_port = self.ui.lineEdit_source_port.text().strip()
        if not source_port:
            raise ValueError("Source port is required")
        try:
            config['source_port'] = int(source_port)
        except ValueError:
            raise ValueError("Source port must be a valid number")
            
        # Target IP and port
        config['target_ip'] = self.ui.lineEdit_target_ip.text().strip()
        if not config['target_ip']:
            raise ValueError("Target IP is required")
            
        target_port = self.ui.lineEdit_target_port.text().strip()
        if not target_port:
            raise ValueError("Target port is required")
        try:
            config['target_port'] = int(target_port)
        except ValueError:
            raise ValueError("Target port must be a valid number")
            
        # DoIP addresses
        source_addr = self.ui.lineEdit_source_addr.text().strip()
        if not source_addr:
            raise ValueError("Source address is required")
        try:
            config['source_addr'] = int(source_addr, 16) if source_addr.startswith('0x') else int(source_addr)
        except ValueError:
            raise ValueError("Source address must be a valid hex number")
            
        target_addr = self.ui.lineEdit_target_addr.text().strip()
        if not target_addr:
            raise ValueError("Target address is required")
        try:
            config['target_addr'] = int(target_addr, 16) if target_addr.startswith('0x') else int(target_addr)
        except ValueError:
            raise ValueError("Target address must be a valid hex number")
            
        # MAC address (optional)
        config['mac_address'] = self.ui.lineEdit_mac.text().strip()
        
        return uiData_Config(
            interface   = config['interface'],
            source_ip   = config['source_ip'],
            source_port = config['source_port'],
            target_ip   = config['target_ip'],
            target_port = config['target_port'],
            source_addr = config['source_addr'],
            target_addr = config['target_addr'],
            mac_address = config['mac_address']
        )
        
    def get_uds_message(self) -> uiData_udsMessage:
        """
        Get UDS message from UI and convert to bytes.
        
        Returns:
            uiData_udsMessage: UDS message data
            
        Raises:
            ValueError: If message format is invalid
        """
        message_text = self.ui.lineEdit_uds_message.text().strip()
        
        if not message_text:
            raise ValueError("UDS message cannot be empty")
            
        # Normalize separators
        hex_str = message_text.replace('0x', '').replace('0X', '')
        hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
        hex_str = hex_str.replace(' ', '')  # Remove all spaces
        
        if len(hex_str) % 2 != 0:
            raise ValueError("UDS message must have even number of hex characters")
            
        try:
            message_bytes = bytes.fromhex(hex_str)
        except ValueError:
            raise ValueError("Invalid hex format. Use format: 22 F1 90 or 22F190")
            
        return uiData_udsMessage(
            uds_message      = message_bytes,
            uds_message_text = message_text
        )
        
    def set_network_interfaces(self, interfaces: List[str]):
        """
        Set available network interfaces in combo box.
        
        Args:
            interfaces: List of network interface names
        """
        self.ui.comboBox_interface.clear()
        self.ui.comboBox_interface.addItems(interfaces)
        
    def set_connected(self, connected: bool):
        """
        Update connection state.
        
        Args:
            connected: Connection status
        """
        self.is_connected = connected
        
        if connected:
            self.ui.pushButton_connect.setText("Disconnect")
            self.ui.pushButton_connect.setStyleSheet(
                "QPushButton { background-color: #f44336; color: white; font-weight: bold; }"
            )
            self.ui.pushButton_send.setEnabled(True)
        else:
            self.ui.pushButton_connect.setText("Connect")
            self.ui.pushButton_connect.setStyleSheet(
                "QPushButton { background-color: #4CAF50; color: white; font-weight: bold; }"
            )
            self.ui.pushButton_send.setEnabled(False)
            self.statusBar().showMessage("Disconnected")
            
    def disconnect_device(self):
        """Disconnect from device."""
        if self.doip_session and self.doip_session.is_connected():
            try:
                self.log_message("Disconnecting...", "INFO")
                self.doip_session.deactivate_routing()
                self.doip_session.disconnect()
                self.log_message("Disconnected successfully", "INFO")
            except Exception as e:
                self.log_error(f"Error during disconnect: {e}")
            finally:
                self.doip_session = None
        
        self.set_connected(False)
        
    def log_message(self, message: str, msg_type: str = "INFO"):
        """
        Add message to log window.
        
        Args:
            message: Message to log
            msg_type: Message type (INFO, SEND, RECV, ERROR, WARNING)
        """
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        # Color coding based on message type
        color_map = {
            "INFO"   : "#808080",   # Gray
            "SEND"   : "#2196F3",   # Blue
            "RECV"   : "#4CAF50",   # Green
            "ERROR"  : "#f44336",   # Red
            "WARNING": "#FF9800"    # Orange
        }
        
        color = color_map.get(msg_type, "#000000")
        
        # Format message with HTML
        formatted_message = f'<span style="color: {color};">[{timestamp}] [{msg_type}] {message}</span>'
        
        # Append to log
        cursor = self.ui.textEdit_log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.ui.textEdit_log.setTextCursor(cursor)
        self.ui.textEdit_log.insertHtml(formatted_message + "<br>")
        
        # Scroll to bottom
        scrollbar = self.ui.textEdit_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())
        
    def log_received_message(self, data: bytes):
        """
        Log received UDS message.
        
        Args:
            data: Received data as bytes
        """
        hex_str = ' '.join(f'{b:02X}' for b in data)
        self.log_message(f"RX: {hex_str}", "RECV")
        
    def log_error(self, error: str):
        """
        Log error message.
        
        Args:
            error: Error message
        """
        self.log_message(error, "ERROR")
        
    def log_warning(self, warning: str):
        """
        Log warning message.
        
        Args:
            warning: Warning message
        """
        self.log_message(warning, "WARNING")

    def _connect_doip(self, config: uiData_Config) -> dict:
        """Connect to DoIP device (runs in worker thread)."""
        try:
            # Create session
            session = DoIPSession(
                host=config.target_ip,
                port=config.target_port,
                source_address=config.source_addr,
                target_address=config.target_addr,
            )
            
            # Connect TCP
            session.connect()
            
            # Activate routing
            if not session.activate_routing():
                raise RoutingActivationError("Routing activation failed", 0x00)
            
            return {"success": True, "session": session, "error": None}
            
        except ConnectionError as e:
            return {"success": False, "session": None, "error": f"Connection failed: {e}"}
        except RoutingActivationError as e:
            return {"success": False, "session": None, "error": f"Routing activation failed: {e}"}
        except Exception as e:
            return {"success": False, "session": None, "error": f"Unexpected error: {e}"}
    
    def _on_connect_finished(self, result: dict):
        """Handle connection result (runs in main thread)."""
        self.ui.pushButton_connect.setEnabled(True)
        
        if result["success"]:
            self.doip_session = result["session"]
            config = self.get_config()
            self.log_message(f"✓ TCP connected to {config.target_ip}:{config.target_port}", "INFO")
            self.log_message(f"✓ Routing activated (src: 0x{config.source_addr:04X}, tgt: 0x{config.target_addr:04X})", "INFO")
            self.set_connected(True)
            self.statusBar().showMessage("Connected")
        else:
            self.log_error(result["error"])
            self.statusBar().showMessage("Connection failed")
    
    def _send_uds(self, uds_bytes: bytes) -> dict:
        """Send UDS message and receive response (runs in worker thread)."""
        try:
            if not self.doip_session or not self.doip_session.is_connected():
                return {"success": False, "error": "Not connected"}
            
            # Send diagnostic message
            self.doip_session.send_diagnostic(uds_bytes)
            
            # Receive response
            response = self.doip_session.recv_diagnostic_response()
            
            if response:
                src, tgt, data = response
                return {
                    "success": True,
                    "response": data,
                    "src_addr": src,
                    "tgt_addr": tgt,
                    "error": None
                }
            else:
                return {"success": False, "error": "Timeout - no response"}
                
        except DiagnosticNackError as e:
            return {
                "success": False,
                "error": f"DoIP NACK (code: 0x{e.nack_code:02X}): {e}",
                "nack_code": e.nack_code
            }
        except RoutingActivationError as e:
            return {
                "success": False,
                "error": f"Routing error (code: 0x{e.response_code:02X}): {e}",
                "fatal": True
            }
        except DoIPProtocolError as e:
            return {
                "success": False,
                "error": f"DoIP protocol error: {e}"
            }
        except (ConnectionError, OSError) as e:
            return {
                "success": False,
                "error": f"Connection error: {e}",
                "fatal": True
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"Unexpected error: {e}"
            }
    
    def _on_send_finished(self, result: dict):
        """Handle send result (runs in main thread)."""
        self.ui.pushButton_send.setEnabled(True)
        
        if result["success"]:
            # Log response
            data = result["response"]
            hex_str = ' '.join(f'{b:02X}' for b in data)
            self.log_message(f"RX: {hex_str}", "RECV")
            self.log_message(f"   From: 0x{result['src_addr']:04X} → To: 0x{result['tgt_addr']:04X}", "INFO")
            
            # Parse response type
            if len(data) > 0:
                if data[0] == 0x7F and len(data) >= 3:
                    self.log_warning(f"   Negative Response (NRC: 0x{data[2]:02X})")
                else:
                    self.log_message(f"   Positive Response (Service: 0x{data[0]:02X})", "INFO")
        else:
            self.log_error(result["error"])
            
            # Fatal errors require disconnect
            if result.get("fatal", False):
                self.log_warning("Connection lost, disconnecting...")
                self.disconnect_device()

    def get_ui_data(self) -> uiData:
        """
        Extract all current data on the UI screen including all config and uds message input
        """
        try:
            config = self.get_config()
        except Exception as e:
            config = {"error": str(e)}
        try:
            uds_message = self.get_uds_message()
        except Exception as e:
            uds_message = b""

        return uiData(
            config         = config,
            uds_message    = uds_message,
            log            = self.ui.textEdit_log.toPlainText(),
            is_connected   = self.is_connected,
            interface_list = [self.ui.comboBox_interface.itemText(i) for i in range(self.ui.comboBox_interface.count())]
        )

class WorkerThread(QThread):
    finished = pyqtSignal(object)

    def __init__(self, function, *args):
        super().__init__()
        self.function = function
        self.args     = args

    def run(self):
        result = self.function(*self.args)
        self.finished.emit(result)

def run():
    """Run the application."""
    app = QApplication(sys.argv)
    # Set application metadata
    app.setApplicationName("FDoIP")
    app.setApplicationVersion("V1.0.0")

    window = MainWindow()
    window.show()

    # Save config on close
    def on_close_event(event):
        try:
            config = window.get_config()
            window.save_config_to_file(config)
        except Exception:
            pass
        event.accept()
    window.closeEvent = on_close_event

    sys.exit(app.exec())