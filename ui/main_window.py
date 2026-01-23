"""Main window for DoIP UDS Diagnostic Tool."""

import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Optional, List
from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog, QTableWidgetItem, QDialog, QCheckBox
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QThread
from PyQt6.QtGui import QTextCursor, QColor

from .ui_mainwindow import Ui_MainWindow
from .message_dialog import MessageDialog
import os
import json

from utils.logger import get_logger
from utils.config import DATA_DIR, SECA_TOOL_DIR

LOG_DIR = os.path.join(os.path.dirname(DATA_DIR), ".log")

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
    MESSAGE_FILE = os.path.join(DATA_DIR, "fdoip_messages.json")
    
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
        
        # Keep session timer
        self.keep_session_timer = QTimer()
        self.keep_session_timer.setInterval(2000)  # Send 3E 00 every 2 seconds
        self.keep_session_timer.timeout.connect(self._send_tester_present)
        
        # Message library storage (full data including description)
        self.messages = []
        
        # Periodic message timers {row: QTimer}
        self.periodic_timers = {}
        
        # Log file settings
        self.log_file_path = None
        self.log_file_handle = None
        self._ensure_log_directory()
        
        # Initialize UI components
        self._init_ui()
        
        # Connect signals
        self._connect_signals()

        # Load config from file if exists
        self.load_config_from_file()
        
        # Load message library
        self.load_messages()
        
    def _init_ui(self):
        """Initialize UI components."""
        # Default values now set in .ui file
        # Setup message table columns (one-time setup)
        self._setup_message_table_columns()
    
    def _setup_message_table_columns(self):
        """Setup message table column widths and resize modes (one-time setup)."""
        from PyQt6.QtWidgets import QHeaderView
        header = self.ui.tableWidget_messages.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)  # Send button
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)  # Seq checkbox
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)  # Message (hex) - to ra
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)  # Name
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)  # Periodic checkbox
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)  # Period spinbox
        header.resizeSection(0, 45)  # Send: 45px
        header.resizeSection(1, 40)  # Seq: 40px
        header.resizeSection(3, 150)  # Name: 150px
        header.resizeSection(4, 50)  # Periodic: 50px
        header.resizeSection(5, 85)  # Period: 85px (đủ "10000 ms")
        header.resizeSection(3, 150)  # Name: 150px
        self.ui.lineEdit_source_addr.setText("0x0E80")
        self.ui.lineEdit_target_addr.setText("0x1234")
        
        # Disable send button initially
        self.ui.pushButton_send.setEnabled(False)
        
        # Disable diagnostic operation buttons initially (until connected)
        self._set_diagnostic_buttons_enabled(False)
        
        # Initialize log file path with timestamp
        self._init_log_file_path()
        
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
        
        # Diagnostic operation buttons
        self.ui.pushButton_default_session.clicked.connect(self.on_default_session)
        self.ui.pushButton_extended_session.clicked.connect(self.on_extended_session)
        self.ui.pushButton_programming_session.clicked.connect(self.on_programming_session)
        self.ui.pushButton_tester_present.clicked.connect(self.on_tester_present)
        self.ui.checkBox_keep_session.toggled.connect(self.on_keep_session_toggled)
        self.ui.pushButton_security_unlock.clicked.connect(self.on_security_unlock)
        
        # Message library buttons
        self.ui.pushButton_add_message.clicked.connect(self.on_add_message)
        self.ui.pushButton_edit_message.clicked.connect(self.on_edit_message)
        self.ui.pushButton_delete_message.clicked.connect(self.on_delete_message)
        self.ui.pushButton_send_sequence.clicked.connect(self.on_send_sequence)
        self.ui.tableWidget_messages.cellClicked.connect(self.on_message_cell_clicked)
        self.ui.tableWidget_messages.itemChanged.connect(self.on_message_item_changed)
        
        # Enable drag-drop reordering
        self.ui.tableWidget_messages.model().rowsMoved.connect(self.on_messages_reordered)
        
        # Log auto-save controls
        self.ui.checkBox_auto_save_log.toggled.connect(self.on_auto_save_log_toggled)
        self.ui.pushButton_browse_log.clicked.connect(self.on_browse_log_path)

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
                'ip'             : ip,
                'port'           : 13400,                 # Default DoIP port
                'logical_address': logical_addr,
                'vin'            : vin,
                'eid'            : info.get('eid', ''),
                'gid'            : info.get('gid', '')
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
        device_key = f"{device['ip']}_{device['logical_address']:04X}"
        
        # Try to load saved config for this device
        saved_config = self._load_device_config(device_key)
        
        if saved_config:
            # Load saved configuration for this device
            self.ui.lineEdit_source_ip.setText(saved_config.get('source_ip', ''))
            self.ui.lineEdit_source_port.setText(str(saved_config.get('source_port', 13400)))
            self.ui.lineEdit_target_ip.setText(saved_config.get('target_ip', device['ip']))
            self.ui.lineEdit_target_port.setText(str(saved_config.get('target_port', device['port'])))
            
            # Handle source_addr and target_addr (can be int or string)
            source_addr = saved_config.get('source_addr', 0x0E80)
            if isinstance(source_addr, int):
                self.ui.lineEdit_source_addr.setText(f"0x{source_addr:04X}")
            else:
                self.ui.lineEdit_source_addr.setText(str(source_addr))
            
            target_addr = saved_config.get('target_addr', device['logical_address'])
            if isinstance(target_addr, int):
                self.ui.lineEdit_target_addr.setText(f"0x{target_addr:04X}")
            else:
                self.ui.lineEdit_target_addr.setText(str(target_addr))
            
            self.ui.lineEdit_mac.setText(saved_config.get('mac_address', ''))
            self.log_message(f"Loaded saved config for device: {device['vin']}", "INFO")
        else:
            # Auto-fill with default connection info from scan
            self.ui.lineEdit_target_ip.setText(device['ip'])
            self.ui.lineEdit_target_port.setText(str(device['port']))
            self.ui.lineEdit_target_addr.setText(f"0x{device['logical_address']:04X}")
        
        # Fields remain editable (only lock when connected)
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
                
                # Save config (general)
                self.save_config_to_file(config)
                
                # Save device-specific config
                device_name = self.ui.comboBox_interface.currentText()
                if device_name != "-- Select Device --" and device_name in self.scanned_devices:
                    device = self.scanned_devices[device_name]
                    device_key = f"{device['ip']}_{device['logical_address']:04X}"
                    self._save_device_config(device_key, config)
                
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
    
    def _save_device_config(self, device_key: str, config: uiData_Config):
        """
        Save device-specific configuration.
        
        Args:
            device_key: Unique device identifier (e.g., "192.168.1.10_1234")
            config: Configuration to save
        """
        try:
            # Load existing device configs
            device_configs = {}
            devices_config_file = os.path.join(DATA_DIR, "fdoip_devices.json")
            
            if os.path.exists(devices_config_file):
                with open(devices_config_file, "r", encoding="utf-8") as f:
                    device_configs = json.load(f)
            
            # Save config for this device
            if hasattr(config, "__dict__"):
                config_dict = config.__dict__
            else:
                config_dict = dict(config)
            
            device_configs[device_key] = config_dict
            
            # Write back to file
            with open(devices_config_file, "w", encoding="utf-8") as f:
                json.dump(device_configs, f, indent=2)
            
            logger.debug(f"Device config saved for {device_key}")
        except Exception as e:
            logger.error(f"Failed to save device config: {e}")
    
    def _load_device_config(self, device_key: str) -> Optional[dict]:
        """
        Load device-specific configuration.
        
        Args:
            device_key: Unique device identifier (e.g., "192.168.1.10_1234")
            
        Returns:
            Device configuration dict or None if not found
        """
        try:
            devices_config_file = os.path.join(DATA_DIR, "fdoip_devices.json")
            
            if not os.path.exists(devices_config_file):
                return None
            
            with open(devices_config_file, "r", encoding="utf-8") as f:
                device_configs = json.load(f)
            
            return device_configs.get(device_key, None)
        except Exception as e:
            logger.error(f"Failed to load device config: {e}")
            return None
                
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
            self._set_diagnostic_buttons_enabled(True)
            # Lock network fields when connected
            self._set_network_fields_readonly(True)
            self.ui.comboBox_interface.setEnabled(False)
        else:
            self.ui.pushButton_connect.setText("Connect")
            self.ui.pushButton_connect.setStyleSheet(
                "QPushButton { background-color: #4CAF50; color: white; font-weight: bold; }"
            )
            self.ui.pushButton_send.setEnabled(False)
            self._set_diagnostic_buttons_enabled(False)
            # Unlock network fields when disconnected
            self._set_network_fields_readonly(False)
            self.ui.comboBox_interface.setEnabled(True)
            # Stop keep session timer if running
            if self.keep_session_timer.isActive():
                self.keep_session_timer.stop()
                self.ui.checkBox_keep_session.setChecked(False)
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
        
        # Close log file if open
        self._close_log_file()
        
        # Stop all periodic timers
        self._stop_all_periodic_timers()
        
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
        
        # Write to file if auto-save is enabled
        if self.ui.checkBox_auto_save_log.isChecked() and self.log_file_handle:
            try:
                plain_message = f"[{timestamp}] [{msg_type}] {message}\n"
                self.log_file_handle.write(plain_message)
                self.log_file_handle.flush()  # Ensure immediate write
            except Exception as e:
                logger.error(f"Failed to write to log file: {e}")
        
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
    
    # ==================== Diagnostic Operation Methods ====================
    
    def _set_diagnostic_buttons_enabled(self, enabled: bool):
        """Enable or disable all diagnostic operation buttons."""
        self.ui.pushButton_default_session.setEnabled(enabled)
        self.ui.pushButton_extended_session.setEnabled(enabled)
        self.ui.pushButton_programming_session.setEnabled(enabled)
        self.ui.pushButton_tester_present.setEnabled(enabled)
        self.ui.checkBox_keep_session.setEnabled(enabled)
        self.ui.pushButton_security_unlock.setEnabled(enabled)
    
    def _set_network_fields_readonly(self, readonly: bool):
        """Set network configuration fields to read-only or editable."""
        self.ui.lineEdit_source_ip.setReadOnly(readonly)
        self.ui.lineEdit_source_port.setReadOnly(readonly)
        self.ui.lineEdit_target_ip.setReadOnly(readonly)
        self.ui.lineEdit_target_port.setReadOnly(readonly)
        self.ui.lineEdit_source_addr.setReadOnly(readonly)
        self.ui.lineEdit_target_addr.setReadOnly(readonly)
        self.ui.lineEdit_mac.setReadOnly(readonly)
    
    def _send_uds_command(self, command: bytes, description: str):
        """
        Send a UDS command.
        
        Args:
            command: UDS command bytes
            description: Description for logging
        """
        if not self.is_connected or not self.doip_session:
            self.log_error(f"Cannot send {description}: Not connected")
            return
        
        hex_str = ' '.join(f'{b:02X}' for b in command)
        self.log_message(f"Sending {description}: {hex_str}", "SEND")
        
        # Send in worker thread
        worker = WorkerThread(self._send_uds, command)
        worker.finished.connect(lambda result: self._on_diagnostic_send_finished(result, description))
        worker.start()
    
    def _on_diagnostic_send_finished(self, result: dict, description: str):
        """Handle diagnostic command send result."""
        if result["success"]:
            response = result["response"]
            hex_str = ' '.join(f'{b:02X}' for b in response)
            self.log_message(f"{description} response: {hex_str}", "RECV")
        else:
            self.log_error(f"{description} failed: {result['error']}")
    
    def on_default_session(self):
        """Send Default Session (10 01) command."""
        self._send_uds_command(bytes([0x10, 0x01]), "Default Session (10 01)")
    
    def on_extended_session(self):
        """Send Extended Diagnostic Session (10 03) command."""
        self._send_uds_command(bytes([0x10, 0x03]), "Extended Session (10 03)")
    
    def on_programming_session(self):
        """Send Programming Session (10 02) command."""
        self._send_uds_command(bytes([0x10, 0x02]), "Programming Session (10 02)")
    
    def on_tester_present(self):
        """Send Tester Present (3E 00) command."""
        self._send_uds_command(bytes([0x3E, 0x00]), "Tester Present (3E 00)")
    
    def _send_tester_present(self):
        """Internal method to send tester present (called by timer)."""
        if self.is_connected and self.doip_session:
            try:
                # Send tester present silently (no log for auto sends)
                worker = WorkerThread(self._send_uds, bytes([0x3E, 0x00]))
                # Don't connect to finished signal to avoid spam in log
                worker.start()
            except Exception as e:
                logger.debug(f"Auto tester present failed: {e}")
    
    def on_keep_session_toggled(self, checked: bool):
        """Handle keep session toggle."""
        if checked:
            if not self.is_connected:
                self.log_warning("Cannot start keep session: Not connected")
                self.ui.checkBox_keep_session.setChecked(False)
                return
            
            self.keep_session_timer.start()
            self.log_message("Keep session started (3E 00 every 2s)", "INFO")
        else:
            self.keep_session_timer.stop()
            self.log_message("Keep session stopped", "INFO")
    
    def on_security_unlock(self):
        """Handle security unlock button click."""
        if not self.is_connected or not self.doip_session:
            self.log_error("Cannot unlock security: Not connected")
            return
        
        # Get selected security level
        level_text = self.ui.comboBox_security_level.currentText()  # "Level 01", "Level 03", etc.
        level = int(level_text.split()[-1])  # Extract the number
        
        self.log_message(f"Starting security access sequence for Level {level:02X}...", "INFO")
        
        # Security access is a 2-step process:
        # 1. Request seed (27 XX where XX is odd: 01, 03, 05, 07, 09)
        # 2. Send key (27 XX+1 + key bytes)
        
        seed_request = bytes([0x27, level])
        hex_str = ' '.join(f'{b:02X}' for b in seed_request)
        self.log_message(f"Sending seed request: {hex_str}", "SEND")
        
        # Send seed request
        worker = WorkerThread(self._send_uds, seed_request)
        worker.finished.connect(lambda result: self._on_seed_received(result, level))
        worker.start()
    
    def _on_seed_received(self, result: dict, level: int):
        """Handle seed response and send key."""
        if not result["success"]:
            self.log_error(f"Seed request failed: {result['error']}")
            return
        
        response = result["response"]
        hex_str = ' '.join(f'{b:02X}' for b in response)
        self.log_message(f"Seed response: {hex_str}", "RECV")
        
        # Check if positive response (67 XX ...)
        if len(response) < 2 or response[0] != 0x67:
            self.log_error(f"Unexpected seed response: {hex_str}")
            return
        
        # Extract seed (skip service ID and sub-function)
        if len(response) < 3:
            self.log_warning("Seed response too short, assuming already unlocked")
            return
        
        seed = response[2:]
        seed_hex = ' '.join(f'{b:02X}' for b in seed)
        self.log_message(f"Received seed: {seed_hex}", "INFO")
        
        # TODO: Calculate key from seed
        # For now, send dummy key (replace with actual security algorithm)
        self.log_warning("Security key calculation not implemented yet")
        self.log_message("To implement: Use external tool or algorithm to calculate key from seed", "INFO")
        
        # Example: Send key (this will likely fail without proper calculation)
        # key_data = bytes([0x00, 0x00, 0x00, 0x00])  # Dummy key
        # send_key = bytes([0x27, level + 1]) + key_data
        # self._send_uds_command(send_key, f"Security Send Key (27 {level+1:02X})")
    
    # ==================== Message Library Methods ====================
    
    def load_messages(self):
        """Load message templates from file."""
        if not os.path.exists(self.MESSAGE_FILE):
            # Create default messages
            self._create_default_messages()
            return
        
        try:
            with open(self.MESSAGE_FILE, "r", encoding="utf-8") as f:
                self.messages = json.load(f)
            
            self._populate_message_table(self.messages)
            logger.info(f"Loaded {len(self.messages)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to load messages: {e}")
            self._create_default_messages()
    
    def save_messages(self):
        """Save message templates to file."""
        try:
            with open(self.MESSAGE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.messages, f, indent=2)
            
            logger.debug(f"Saved {len(self.messages)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to save messages: {e}")
    
    def _create_default_messages(self):
        """Create default message templates."""
        self.messages = [
            {
                "name": "Read VIN",
                "message": "22 F1 90",
                "description": "Read Vehicle Identification Number (DID F190)"
            },
            {
                "name": "Read ECU Serial Number",
                "message": "22 F1 8C",
                "description": "Read ECU Serial Number (DID F18C)"
            },
            {
                "name": "Read ECU Software Version",
                "message": "22 F1 95",
                "description": "Read ECU Software Version Number (DID F195)"
            },
            {
                "name": "Tester Present",
                "message": "3E 00",
                "description": "Keep session alive"
            },
            {
                "name": "Read DTCs",
                "message": "19 02 AF",
                "description": "Read DTC by status mask (0xAF)"
            },
        ]
        
        self._populate_message_table(self.messages)
        self.save_messages()
    
    def _populate_message_table(self, messages):
        """Populate message table with 6 columns: send button, seq checkbox, message, name, periodic, period."""
        from PyQt6.QtWidgets import QSpinBox, QPushButton
        
        self.ui.tableWidget_messages.setRowCount(0)
        
        for message in messages:
            row = self.ui.tableWidget_messages.rowCount()
            self.ui.tableWidget_messages.insertRow(row)
            
            # Column 0: Send button
            btn_send = QPushButton("►")
            btn_send.setMaximumWidth(40)
            btn_send.setMaximumHeight(25)
            btn_send.setStyleSheet("QPushButton { background-color: #2196F3; color: white; font-weight: bold; font-size: 10px; padding: 2px; }")
            btn_send.clicked.connect(lambda checked, r=row: self._send_message_from_row(r))
            self.ui.tableWidget_messages.setCellWidget(row, 0, btn_send)
            
            # Column 1: Sequence selection checkbox
            from PyQt6.QtWidgets import QWidget, QHBoxLayout
            chk_widget = QWidget()
            chk_layout = QHBoxLayout(chk_widget)
            chk_sequence = QCheckBox()
            chk_sequence.setChecked(False)
            chk_layout.addWidget(chk_sequence)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_layout.setContentsMargins(0, 0, 0, 0)
            self.ui.tableWidget_messages.setCellWidget(row, 1, chk_widget)
            
            # Column 2: Message (hex) - editable
            item_msg = QTableWidgetItem(message.get("message", ""))
            item_msg.setFlags(item_msg.flags() | Qt.ItemFlag.ItemIsEditable)
            self.ui.tableWidget_messages.setItem(row, 2, item_msg)
            
            # Column 3: Name (optional) - editable
            item_name = QTableWidgetItem(message.get("name", ""))
            item_name.setFlags(item_name.flags() | Qt.ItemFlag.ItemIsEditable)
            self.ui.tableWidget_messages.setItem(row, 3, item_name)
            
            # Column 4: Periodic checkbox
            chk_periodic_widget = QWidget()
            chk_periodic_layout = QHBoxLayout(chk_periodic_widget)
            chk_periodic = QCheckBox()
            periodic = message.get("periodic", False)
            chk_periodic.setChecked(periodic)
            chk_periodic.toggled.connect(lambda checked, r=row: self._on_periodic_toggled(r, checked))
            chk_periodic_layout.addWidget(chk_periodic)
            chk_periodic_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_periodic_layout.setContentsMargins(0, 0, 0, 0)
            self.ui.tableWidget_messages.setCellWidget(row, 4, chk_periodic_widget)
            
            # Column 5: Period spinbox
            spin_period = QSpinBox()
            spin_period.setRange(50, 10000)
            spin_period.setValue(message.get("period_ms", 200))
            spin_period.setSuffix(" ms")
            spin_period.setEnabled(periodic)
            self.ui.tableWidget_messages.setCellWidget(row, 5, spin_period)
            
            # Start periodic timer if needed
            if periodic:
                self._start_periodic_timer(row)
        
        # Resize columns to fill width
        self._resize_message_table_columns()
    
    def _resize_message_table_columns(self):
        """Resize message table columns - needed after editing to maintain layout."""
        # Column widths already configured in _setup_message_table_columns
        # This just ensures stretch columns update properly
        self.ui.tableWidget_messages.horizontalHeader().setStretchLastSection(False)
    
    def _get_messages_from_table(self):
        """Get all messages from table."""
        messages = []
        
        for row in range(self.ui.tableWidget_messages.rowCount()):
            name_item = self.ui.tableWidget_messages.item(row, 0)
            message_item = self.ui.tableWidget_messages.item(row, 1)
            description_item = self.ui.tableWidget_messages.item(row, 2)
            
            messages.append({
                "name": name_item.text() if name_item else "",
                "message": message_item.text() if message_item else "",
                "description": description_item.text() if description_item else "",
            })
        
        return messages
    
    def on_add_message(self):
        """Handle add message button click."""
        dialog = MessageDialog(self)
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            
            # Add to messages list
            self.messages.append(data)
            
            # Add to table (only name and message)
            row = self.ui.tableWidget_messages.rowCount()
            self.ui.tableWidget_messages.insertRow(row)
            
            self.ui.tableWidget_messages.setItem(row, 0, QTableWidgetItem(data["name"]))
            self.ui.tableWidget_messages.setItem(row, 1, QTableWidgetItem(data["message"]))
            
            self.ui.tableWidget_messages.resizeColumnsToContents()
            
            # Save to file
            self.save_messages()
            
            self.log_message(f"Added message: {data['name']}", "INFO")
    
    def on_edit_message(self):
        """Handle edit message button click."""
        current_row = self.ui.tableWidget_messages.currentRow()
        
        if current_row < 0:
            self.log_warning("No message selected")
            return
        
        # Get current data from stored messages
        if current_row >= len(self.messages):
            self.log_error("Invalid message index")
            return
        
        current_data = self.messages[current_row]
        
        # Show dialog
        dialog = MessageDialog(self, current_data)
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            
            # Update stored messages
            self.messages[current_row] = data
            
            # Update table columns 2 and 3 (message and name)
            self.ui.tableWidget_messages.setItem(current_row, 2, QTableWidgetItem(data["message"]))
            self.ui.tableWidget_messages.setItem(current_row, 3, QTableWidgetItem(data.get("name", "")))
            
            # Update periodic checkbox (column 4)
            chk_periodic_widget = self.ui.tableWidget_messages.cellWidget(current_row, 4)
            if chk_periodic_widget:
                chk_periodic = chk_periodic_widget.findChild(QCheckBox)
                if chk_periodic:
                    chk_periodic.setChecked(data.get("periodic", False))
            
            # Update period spinbox (column 5)
            from PyQt6.QtWidgets import QSpinBox
            spin_period = self.ui.tableWidget_messages.cellWidget(current_row, 5)
            if spin_period:
                spin_period.setValue(data.get("period_ms", 200))
                spin_period.setEnabled(data.get("periodic", False))
            
            # Save to file (including description)
            self.save_messages()
            
            self.log_message(f"Updated message: {data['name']}", "INFO")
    
    def on_delete_message(self):
        """Handle delete message button click - delete all checked messages or current selection."""
        # First, check if any messages are checked
        checked_rows = []
        for row in range(self.ui.tableWidget_messages.rowCount()):
            chk_widget = self.ui.tableWidget_messages.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked():
                    checked_rows.append(row)
        
        # If no checked messages, delete current selection
        if not checked_rows:
            current_row = self.ui.tableWidget_messages.currentRow()
            if current_row < 0:
                self.log_warning("No message selected")
                return
            checked_rows = [current_row]
        
        # Get message names for confirmation
        message_names = []
        for row in checked_rows:
            if row < len(self.messages):
                message_names.append(self.messages[row].get("name", "Unnamed"))
        
        # Confirm deletion
        if len(checked_rows) == 1:
            confirm_msg = f"Delete message '{message_names[0]}'?"
        else:
            confirm_msg = f"Delete {len(checked_rows)} selected messages?\n\n" + "\n".join(f"- {name}" for name in message_names[:5])
            if len(message_names) > 5:
                confirm_msg += f"\n... and {len(message_names) - 5} more"
        
        reply = QMessageBox.question(
            self,
            "Confirm Delete",
            confirm_msg,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply == QMessageBox.StandardButton.Yes:
            # Sort rows in descending order to delete from bottom up
            checked_rows.sort(reverse=True)
            
            for row in checked_rows:
                # Stop periodic timer if running
                self._stop_periodic_timer(row)
                
                # Remove from stored messages
                if row < len(self.messages):
                    self.messages.pop(row)
                
                # Remove from table
                self.ui.tableWidget_messages.removeRow(row)
            
            # Rebuild timers dict with new row indices
            old_timers = self.periodic_timers.copy()
            self.periodic_timers.clear()
            
            # Recalculate row indices after deletion
            for old_row, timer in old_timers.items():
                # Count how many deleted rows were before this row
                offset = sum(1 for deleted_row in sorted(checked_rows) if deleted_row < old_row)
                new_row = old_row - offset
                if new_row >= 0 and old_row not in checked_rows:
                    self.periodic_timers[new_row] = timer
            
            self.save_messages()
            
            if len(checked_rows) == 1:
                self.log_message(f"Deleted message: {message_names[0]}", "INFO")
            else:
                self.log_message(f"Deleted {len(checked_rows)} messages", "INFO")
    
    def on_send_selected_message(self):
        """Handle send selected message button click."""
        current_row = self.ui.tableWidget_messages.currentRow()
        
        if current_row < 0:
            self.log_warning("No message selected")
            return
        
        self._send_message_from_row(current_row)
    
    def on_message_double_clicked(self, row, column):
        """Handle message table double click."""
        self._send_message_from_row(row)
    
    def _send_message_from_row(self, row):
        """Send message from table row."""
        if not self.is_connected or not self.doip_session:
            self.log_error("Not connected to device")
            return
        
        # Column 2 is the message hex, column 3 is the name
        message_item = self.ui.tableWidget_messages.item(row, 2)
        name_item = self.ui.tableWidget_messages.item(row, 3)
        
        if not message_item:
            return
        
        message_hex = message_item.text()
        message_name = name_item.text() if name_item else "Message"
        
        try:
            # Convert hex string to bytes
            hex_str = message_hex.replace('0x', '').replace('0X', '')
            hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
            hex_str = hex_str.replace(' ', '')
            
            message_bytes = bytes.fromhex(hex_str)
            
            # Log sending message with name
            hex_display = ' '.join(f'{b:02X}' for b in message_bytes)
            self.log_message(f"TX [{message_name}]: {hex_display}", "SEND")
            
            # Disable send button during transmission
            self.ui.pushButton_send.setEnabled(False)
            
            # Send in worker thread
            self.worker_thread = WorkerThread(self._send_uds, message_bytes)
            self.worker_thread.finished.connect(self._on_send_finished)
            self.worker_thread.start()
            
        except ValueError as e:
            self.log_error(f"Invalid hex format in message '{message_name}': {e}")
    
    # ==================== Log Auto-Save Methods ====================
    
    def _ensure_log_directory(self):
        """Ensure log directory exists."""
        if not os.path.exists(LOG_DIR):
            try:
                os.makedirs(LOG_DIR)
                logger.info(f"Created log directory: {LOG_DIR}")
            except Exception as e:
                logger.error(f"Failed to create log directory: {e}")
    
    def _init_log_file_path(self):
        """Initialize log file path with timestamp."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"session_{timestamp}.log"
        self.log_file_path = os.path.join(LOG_DIR, filename)
        self.ui.lineEdit_log_path.setText(self.log_file_path)
    
    def _open_log_file(self):
        """Open log file for writing."""
        try:
            if self.log_file_handle:
                self._close_log_file()
            
            # Ensure directory exists
            log_dir = os.path.dirname(self.log_file_path)
            if not os.path.exists(log_dir):
                os.makedirs(log_dir)
            
            self.log_file_handle = open(self.log_file_path, 'a', encoding='utf-8')
            logger.info(f"Opened log file: {self.log_file_path}")
            
            # Write header
            header = f"=== DoIP Diagnostic Session Log ===\n"
            header += f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
            header += f"{'='*50}\n\n"
            self.log_file_handle.write(header)
            self.log_file_handle.flush()
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to open log file: {e}")
            QMessageBox.warning(
                self,
                "Log File Error",
                f"Failed to open log file:\n{self.log_file_path}\n\nError: {e}"
            )
            return False
    
    def _close_log_file(self):
        """Close log file if open."""
        if self.log_file_handle:
            try:
                # Write footer
                footer = f"\n{'='*50}\n"
                footer += f"Ended: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                footer += f"=== End of Log ===\n"
                self.log_file_handle.write(footer)
                
                self.log_file_handle.close()
                self.log_file_handle = None
                logger.info("Closed log file")
            except Exception as e:
                logger.error(f"Failed to close log file: {e}")
    
    def on_auto_save_log_toggled(self, checked: bool):
        """Handle auto-save log checkbox toggle."""
        if checked:
            # Open log file
            if self._open_log_file():
                self.log_message(f"Auto-save log enabled: {self.log_file_path}", "INFO")
            else:
                # Failed to open, uncheck the checkbox
                self.ui.checkBox_auto_save_log.setChecked(False)
        else:
            # Close log file
            self._close_log_file()
            self.log_message("Auto-save log disabled", "INFO")
    
    def on_browse_log_path(self):
        """Handle browse log path button click."""
        # Get initial directory
        initial_dir = os.path.dirname(self.log_file_path) if self.log_file_path else LOG_DIR
        
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Select Log File",
            os.path.join(initial_dir, f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
            "Log Files (*.log);;All Files (*)"
        )
        
        if filename:
            # Close current file if open
            was_enabled = self.ui.checkBox_auto_save_log.isChecked()
            if was_enabled:
                self._close_log_file()
            
            # Update path
            self.log_file_path = filename
            self.ui.lineEdit_log_path.setText(filename)
            
            # Reopen if was enabled
            if was_enabled:
                self._open_log_file()
            
            self.log_message(f"Log file path updated: {filename}", "INFO")
    
    # ===== Periodic Sending Methods =====
    
    def _on_periodic_toggled(self, row: int, checked: bool):
        """Handle periodic checkbox toggle."""
        # Enable/disable period spinbox
        spin_period = self.ui.tableWidget_messages.cellWidget(row, 5)
        if spin_period:
            spin_period.setEnabled(checked)
        
        # Start/stop periodic timer
        if checked:
            self._start_periodic_timer(row)
        else:
            self._stop_periodic_timer(row)
        
        # Update stored message data
        if row < len(self.messages):
            self.messages[row]["periodic"] = checked
            if spin_period:
                self.messages[row]["period_ms"] = spin_period.value()
            self.save_messages()
    
    def _start_periodic_timer(self, row: int):
        """Start periodic timer for message at row."""
        if not self.is_connected:
            return
        
        # Stop existing timer if any
        self._stop_periodic_timer(row)
        
        # Get period from spinbox
        spin_period = self.ui.tableWidget_messages.cellWidget(row, 4)
        if not spin_period:
            return
        
        period_ms = spin_period.value()
        
        # Create and start timer
        timer = QTimer(self)
        timer.timeout.connect(lambda: self._send_periodic_message(row))
        timer.start(period_ms)
        
        self.periodic_timers[row] = timer
        logger.debug(f"Started periodic timer for row {row} with period {period_ms}ms")
    
    def _stop_periodic_timer(self, row: int):
        """Stop periodic timer for message at row."""
        if row in self.periodic_timers:
            self.periodic_timers[row].stop()
            self.periodic_timers[row].deleteLater()
            del self.periodic_timers[row]
            logger.debug(f"Stopped periodic timer for row {row}")
    
    def _stop_all_periodic_timers(self):
        """Stop all periodic timers."""
        for timer in self.periodic_timers.values():
            timer.stop()
            timer.deleteLater()
        self.periodic_timers.clear()
        logger.debug("Stopped all periodic timers")
    
    def _send_periodic_message(self, row: int):
        """Send periodic message from row."""
        if not self.is_connected or row >= len(self.messages):
            return
        
        message_hex = self.messages[row]["message"]
        name = self.messages[row]["name"]
        
        try:
            # Parse message bytes
            hex_str = message_hex.replace('0x', '').replace('0X', '')
            hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
            hex_str = hex_str.replace(' ', '')
            message_bytes = bytes.fromhex(hex_str)
            
            # Log sending periodic message
            hex_display = ' '.join(f'{b:02X}' for b in message_bytes)
            self.log_message(f"TX [PERIODIC-{name}]: {hex_display}", "SEND")
            
            # Send in worker thread (don't disable UI since periodic)
            worker = WorkerThread(self._send_uds, message_bytes)
            worker.finished.connect(lambda result: self._on_periodic_send_finished(result, name))
            worker.start()
            
        except Exception as e:
            logger.error(f"Failed to send periodic message '{name}': {e}")
            self.log_error(f"Periodic message '{name}' failed: {e}")
    
    def on_message_cell_clicked(self, row: int, col: int):
        """Handle message table cell click."""
        # Update period in message data when spinbox changes
        if col == 5:  # Period column
            spin_period = self.ui.tableWidget_messages.cellWidget(row, 5)
            if spin_period and row < len(self.messages):
                self.messages[row]["period_ms"] = spin_period.value()
                
                # Restart timer if periodic is active
                chk_periodic_widget = self.ui.tableWidget_messages.cellWidget(row, 4)
                if chk_periodic_widget:
                    chk_periodic = chk_periodic_widget.findChild(QCheckBox)
                    if chk_periodic and chk_periodic.isChecked():
                        self._start_periodic_timer(row)
                
                self.save_messages()
    
    def on_message_item_changed(self, item: QTableWidgetItem):
        """Handle quick edit of message or name (auto-save on focus loss)."""
        if not item:
            return
        
        row = item.row()
        col = item.column()
        
        # Only allow editing columns 2 (Message) and 3 (Name)
        if col not in [2, 3] or row >= len(self.messages):
            return
        
        new_value = item.text().strip()
        
        # Update message data
        if col == 2:  # Message column
            # Validate hex format
            try:
                hex_str = new_value.replace('0x', '').replace('0X', '')
                hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
                hex_str = hex_str.replace(' ', '')
                if hex_str and len(hex_str) % 2 == 0:
                    bytes.fromhex(hex_str)
                    self.messages[row]["message"] = new_value
                    self.save_messages()
                    self.log_message(f"Updated message: {new_value}", "INFO")
                else:
                    # Invalid format, revert
                    item.setText(self.messages[row]["message"])
                    self.log_warning("Invalid hex format")
            except ValueError:
                # Invalid hex, revert
                item.setText(self.messages[row]["message"])
                self.log_warning("Invalid hex format")
        
        elif col == 3:  # Name column
            self.messages[row]["name"] = new_value
            self.save_messages()
            self.log_message(f"Updated name: {new_value}", "INFO")
    
    # ===== Sequence Sending Methods =====
    
    def on_send_sequence(self):
        """Send selected messages in sequence."""
        if not self.is_connected or not self.doip_session:
            QMessageBox.warning(self, "Not Connected", "Please connect to target before sending sequence.")
            return
        
        # Collect checked messages
        sequence = []
        for row in range(self.ui.tableWidget_messages.rowCount()):
            chk_widget = self.ui.tableWidget_messages.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked() and row < len(self.messages):
                    sequence.append({
                        "row": row,
                        "name": self.messages[row]["name"],
                        "message": self.messages[row]["message"]
                    })
        
        if not sequence:
            QMessageBox.information(self, "No Selection", "Please select messages to send in sequence.")
            return
        
        self.log_message(f"[SEQUENCE] Sending {len(sequence)} messages...", "INFO")
        
        # Disable send button during sequence
        self.ui.pushButton_send.setEnabled(False)
        self.ui.pushButton_send_sequence.setEnabled(False)
        
        # Start sequence in worker thread
        self.worker_thread = WorkerThread(self._send_sequence_worker, sequence)
        self.worker_thread.finished.connect(self._on_sequence_finished)
        self.worker_thread.start()
    
    def _send_sequence_worker(self, sequence):
        """Worker function to send sequence of messages."""
        results = []
        for i, msg_data in enumerate(sequence):
            try:
                message_hex = msg_data["message"]
                name = msg_data["name"]
                
                # Parse message bytes
                hex_str = message_hex.replace('0x', '').replace('0X', '')
                hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
                hex_str = hex_str.replace(' ', '')
                message_bytes = bytes.fromhex(hex_str)
                
                # Send using _send_uds (blocking in worker thread)
                result = self._send_uds(message_bytes)
                
                results.append({
                    "index": i + 1,
                    "name": name,
                    "message": message_hex,
                    "result": result
                })
                
                # Add delay between messages (except last one)
                if i < len(sequence) - 1:
                    import time
                    time.sleep(0.1)  # 100ms delay
                    
            except Exception as e:
                logger.error(f"Failed to send sequence message '{msg_data['name']}': {e}")
                results.append({
                    "index": i + 1,
                    "name": msg_data["name"],
                    "message": msg_data["message"],
                    "error": str(e)
                })
                break
        
        return results
    
    def _on_sequence_finished(self, results):
        """Handle sequence send completion."""
        # Re-enable buttons
        if self.is_connected:
            self.ui.pushButton_send.setEnabled(True)
        self.ui.pushButton_send_sequence.setEnabled(True)
        
        # Log results
        success_count = sum(1 for r in results if "error" not in r and r.get("result", {}).get("success", False))
        total_count = len(results)
        
        self.log_message(f"[SEQUENCE] Complete: {success_count}/{total_count} messages sent successfully", "INFO")
        
        # Log any errors
        for result in results:
            if "error" in result:
                self.log_error(f"[SEQUENCE {result['index']}] {result['name']}: {result['error']}")
    
    def _on_periodic_send_finished(self, result: dict, message_name: str):
        """Handle periodic message send completion."""
        if not result.get("success", False):
            error_msg = result.get("error", "Unknown error")
            logger.error(f"Periodic message '{message_name}' failed: {error_msg}")
    
    def on_messages_reordered(self, parent, start, end, destination, row):
        """Handle message table row reorder via drag-drop."""
        # Rebuild messages list from table order
        new_messages = []
        for r in range(self.ui.tableWidget_messages.rowCount()):
            if r < len(self.messages):
                # Get message data from current row
                msg_item = self.ui.tableWidget_messages.item(r, 2)
                name_item = self.ui.tableWidget_messages.item(r, 3)
                if msg_item:
                    # Find corresponding message in old list
                    msg_text = msg_item.text()
                    for msg in self.messages:
                        if msg["message"] == msg_text:
                            new_messages.append(msg)
                            break
        
        if new_messages:
            self.messages = new_messages
            self.save_messages()
            self.log_message("Message order updated", "INFO")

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
        
        # Close log file if open
        window._close_log_file()
        
        event.accept()
    window.closeEvent = on_close_event

    sys.exit(app.exec())