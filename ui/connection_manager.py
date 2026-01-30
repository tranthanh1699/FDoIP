"""Connection manager for DoIP diagnostic tool.

This module handles all connection-related operations:
- Device scanning
- Device selection and configuration
- Connection/disconnection
- Device config persistence
"""

import os
import json
from typing import Dict, Optional, Callable
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QLineEdit, QPushButton

from fdoip import (
    scan_devices,
    DoIPSession,
    RoutingActivationError,
)

from utils.logger import get_logger
from utils.config import DEVICES_CONFIG_FILE
from .threading import WorkerThread
from .ui_data import uiData_Config

logger = get_logger(__name__)


class ConnectionManager(QObject):
    """Manages DoIP device scanning, connection, and configuration.
    
    This class handles:
    - Network scanning for DoIP devices
    - Device selection and UI population
    - Connection establishment and teardown
    - Device configuration persistence
    
    Signals:
        scan_started: Emitted when scan begins
        scan_finished: Emitted when scan completes with device count
        device_selected: Emitted when user selects a device
        connected: Emitted when connection succeeds
        disconnected: Emitted when disconnected
        connection_failed: Emitted when connection fails with error message
        log_message: Emitted to log messages (msg, msg_type)
    """
    
    # Signals
    scan_started = pyqtSignal()
    scan_finished = pyqtSignal(int)  # device count
    device_selected = pyqtSignal(str)  # device name
    connected = pyqtSignal(object)  # DoIPSession object
    disconnected = pyqtSignal()
    connection_failed = pyqtSignal(str)  # error message
    log_message = pyqtSignal(str, str)  # message, msg_type
    
    def __init__(
        self,
        scan_button: QPushButton,
        connect_button: QPushButton,
        interface_combo: QComboBox,
        source_ip_edit: QLineEdit,
        source_port_edit: QLineEdit,
        target_ip_edit: QLineEdit,
        target_port_edit: QLineEdit,
        source_addr_edit: QLineEdit,
        target_addr_edit: QLineEdit,
        mac_edit: QLineEdit,
    ):
        """Initialize connection manager.
        
        Args:
            scan_button: Button to trigger scan
            connect_button: Button to trigger connect/disconnect
            interface_combo: Combobox for device selection
            source_ip_edit: LineEdit for source IP
            source_port_edit: LineEdit for source port
            target_ip_edit: LineEdit for target IP
            target_port_edit: LineEdit for target port
            source_addr_edit: LineEdit for source address
            target_addr_edit: LineEdit for target address
            mac_edit: LineEdit for MAC address
        """
        super().__init__()
        
        # UI widgets
        self.scan_button = scan_button
        self.connect_button = connect_button
        self.interface_combo = interface_combo
        self.source_ip_edit = source_ip_edit
        self.source_port_edit = source_port_edit
        self.target_ip_edit = target_ip_edit
        self.target_port_edit = target_port_edit
        self.source_addr_edit = source_addr_edit
        self.target_addr_edit = target_addr_edit
        self.mac_edit = mac_edit
        
        # Connection state
        self.is_connected = False
        self.doip_session: Optional[DoIPSession] = None
        self.worker_thread: Optional[WorkerThread] = None
        self.is_worker_busy = False
        
        # Scanned devices storage
        self.scanned_devices: Dict[str, dict] = {}
        
        # Connect signals
        self.scan_button.clicked.connect(self.on_scan_clicked)
        self.connect_button.clicked.connect(self.on_connect_clicked)
        self.interface_combo.currentTextChanged.connect(self.on_device_selected)
    
    def _format_mac_address(self, mac: str) -> str:
        """Format MAC address with colons (e.g., 01:23:45:67:89:AB)."""
        if not mac:
            return ""
        mac_clean = mac.replace(":", "").replace("-", "").replace(" ", "").upper()
        if len(mac_clean) == 12:
            return ":".join(mac_clean[i:i+2] for i in range(0, 12, 2))
        return mac
    
    def _cleanup_worker_thread(self):
        """Cleanup existing worker thread before creating new one."""
        if self.worker_thread is not None:
            try:
                if self.worker_thread.isRunning():
                    logger.warning("Force stopping running worker thread")
                    self.worker_thread.quit()
                    self.worker_thread.wait(1000)
                    if self.worker_thread.isRunning():
                        logger.error("Worker thread did not stop gracefully")
                        self.worker_thread.terminate()
                        self.worker_thread.wait()
                
                try:
                    self.worker_thread.finished.disconnect()
                except TypeError:
                    pass
                
                self.worker_thread.deleteLater()
                self.worker_thread = None
                
            except Exception as e:
                logger.error(f"Error cleaning up worker thread: {e}")
                self.worker_thread = None
                self.is_worker_busy = False
    
    # ==================== Network Configuration Methods ====================
    
    def get_config(self) -> uiData_Config:
        """Get configuration from UI fields.
        
        Returns:
            uiData_Config: Configuration object
            
        Raises:
            ValueError: If required fields are empty or invalid
        """
        config = {}
        
        # Network interface
        config['interface'] = self.interface_combo.currentText()
        
        # Source IP and port
        config['source_ip'] = self.source_ip_edit.text().strip()
        if not config['source_ip']:
            raise ValueError("Source IP is required")
            
        source_port = self.source_port_edit.text().strip()
        if not source_port:
            raise ValueError("Source port is required")
        try:
            config['source_port'] = int(source_port)
        except ValueError:
            raise ValueError("Source port must be a valid number")
            
        # Target IP and port
        config['target_ip'] = self.target_ip_edit.text().strip()
        if not config['target_ip']:
            raise ValueError("Target IP is required")
            
        target_port = self.target_port_edit.text().strip()
        if not target_port:
            raise ValueError("Target port is required")
        try:
            config['target_port'] = int(target_port)
        except ValueError:
            raise ValueError("Target port must be a valid number")
            
        # DoIP addresses
        source_addr = self.source_addr_edit.text().strip()
        if not source_addr:
            raise ValueError("Source address is required")
        try:
            config['source_addr'] = int(source_addr, 16) if source_addr.startswith('0x') else int(source_addr)
        except ValueError:
            raise ValueError("Source address must be a valid hex number")
            
        target_addr = self.target_addr_edit.text().strip()
        if not target_addr:
            raise ValueError("Target address is required")
        try:
            config['target_addr'] = int(target_addr, 16) if target_addr.startswith('0x') else int(target_addr)
        except ValueError:
            raise ValueError("Target address must be a valid hex number")
            
        # MAC address (optional)
        config['mac_address'] = self.mac_edit.text().strip()
        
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
    
    def set_network_fields_readonly(self, readonly: bool):
        """Set network configuration fields to read-only or editable.
        
        Args:
            readonly: True to lock fields, False to unlock
        """
        self.source_ip_edit.setReadOnly(readonly)
        self.source_port_edit.setReadOnly(readonly)
        self.target_ip_edit.setReadOnly(readonly)
        self.target_port_edit.setReadOnly(readonly)
        self.source_addr_edit.setReadOnly(readonly)
        self.target_addr_edit.setReadOnly(readonly)
        self.mac_edit.setReadOnly(readonly)
        self.interface_combo.setEnabled(not readonly)
    
    def is_device_connected(self) -> bool:
        """Check if device is connected.
        
        Returns:
            True if connected, False otherwise
        """
        return self.is_connected
    
    def get_session(self) -> Optional[DoIPSession]:
        """Get current DoIP session.
        
        Returns:
            DoIPSession object if connected, None otherwise
        """
        return self.doip_session
    
    # ==================== Scan Methods ====================
    
    def on_scan_clicked(self):
        """Handle scan button click."""
        if self.is_worker_busy:
            self.log_message.emit("Operation in progress, please wait...", "WARNING")
            return
        
        self.log_message.emit("Scanning for DoIP devices...", "INFO")
        self.scan_button.setEnabled(False)
        self.scan_started.emit()
        
        # Cleanup old worker
        self._cleanup_worker_thread()
        
        self.is_worker_busy = True
        self.worker_thread = WorkerThread(scan_devices)
        self.worker_thread.finished.connect(self._on_scan_finished)
        self.worker_thread.start()
    
    def _on_scan_finished(self, devices):
        """Handle scan results."""
        self.is_worker_busy = False
        self.scan_button.setEnabled(True)
        
        if not devices:
            self.log_message.emit("No DoIP devices found", "WARNING")
            self.scan_finished.emit(0)
            return
        
        self.log_message.emit(f"Found {len(devices)} device(s)", "INFO")
        
        # Clear previous results
        self.scanned_devices.clear()
        self.interface_combo.clear()
        
        # Add placeholder
        self.interface_combo.addItem("-- Select Device --")
        
        # Process each device
        for ip, info in devices:
            vin = info.get('vin', 'Unknown')
            logical_addr = info.get('logical_addr', 0)
            display_name = f"{ip} - VIN:{vin} - Addr:0x{logical_addr:04X}"
            
            # Store device info
            self.scanned_devices[display_name] = {
                'ip': ip,
                'port': 13400,
                'logical_addr': logical_addr,
                'vin': vin,
                'mac_address': info.get('mac_address', ''),
                'gid': info.get('gid', ''),
                'source_ip': info.get('source_ip', '')
            }
            
            # Add to combobox
            self.interface_combo.addItem(display_name)
            
            # Save scanned device info to config
            device_key = f"{ip}_{logical_addr:04X}"
            self._save_scanned_device_config(device_key, self.scanned_devices[display_name])
            
            # Log device info
            self.log_message.emit(f"  └─ {ip}: VIN={vin}, LogAddr=0x{logical_addr:04X}", "INFO")
        
        self.scan_finished.emit(len(devices))
    
    # ==================== Device Selection Methods ====================
    
    def on_device_selected(self, device_name: str):
        """Handle device selection from combobox."""
        if device_name == "-- Select Device --" or device_name not in self.scanned_devices:
            return
        
        device = self.scanned_devices[device_name]
        device_key = f"{device['ip']}_{device['logical_addr']:04X}"
        
        # Load saved config first (user-configured values take priority)
        saved_config = self._load_device_config(device_key)
        
        if saved_config:
            self._populate_ui_from_config(saved_config)
            self.log_message.emit(f"Loaded saved config for device: {device['vin']}", "INFO")
        else:
            # First time - use scanned info + defaults
            config = {
                'source_ip': device.get('source_ip', ''),
                'source_port': 13400,
                'source_addr': 0x0E80,
                'target_ip': device['ip'],
                'target_port': device['port'],
                'target_addr': device['logical_addr'],
                'mac_address': device.get('mac_address', '')
            }
            self._populate_ui_from_config(config)
        
        self.log_message.emit(f"Selected device: {device['vin']} at {device['ip']}", "INFO")
        self.device_selected.emit(device_name)
    
    def _populate_ui_from_config(self, config: dict):
        """Populate UI fields from config dict."""
        self.source_ip_edit.setText(config.get('source_ip', ''))
        self.source_port_edit.setText(str(config.get('source_port', 13400)))
        self.target_ip_edit.setText(config.get('target_ip', ''))
        self.target_port_edit.setText(str(config.get('target_port', 13400)))
        
        # Source address
        source_addr = config.get('source_addr', 0x0E80)
        if isinstance(source_addr, int):
            self.source_addr_edit.setText(f"0x{source_addr:04X}")
        else:
            self.source_addr_edit.setText(str(source_addr))
        
        # Target address
        target_addr = config.get('target_addr', 0x1234)
        if isinstance(target_addr, int):
            self.target_addr_edit.setText(f"0x{target_addr:04X}")
        else:
            self.target_addr_edit.setText(str(target_addr))
        
        # MAC address
        self.mac_edit.setText(self._format_mac_address(config.get('mac_address', '')))
    
    # ==================== Connection Methods ====================
    
    def on_connect_clicked(self):
        """Handle connect button click."""
        if self.is_connected:
            self.disconnect()
        else:
            self.connect()
    
    def connect(self, config: Optional[uiData_Config] = None):
        """Connect to DoIP device.
        
        Args:
            config: Configuration to use. If None, gets from UI.
        """
        try:
            if config is None:
                config = self.get_config()
            
            # Disable connect button during connection
            self.connect_button.setEnabled(False)
            self.log_message.emit(f"Connecting to {config.target_ip}:{config.target_port}...", "INFO")
            
            # Save device-specific config
            device_name = self.interface_combo.currentText()
            if device_name != "-- Select Device --" and device_name in self.scanned_devices:
                device = self.scanned_devices[device_name]
                device_key = f"{device['ip']}_{device['logical_addr']:04X}"
                self._save_device_config(device_key, config)
            
            # Cleanup old worker
            self._cleanup_worker_thread()
            
            # Create and run connection in worker thread
            self.is_worker_busy = True
            self.worker_thread = WorkerThread(self._connect_doip, config)
            self.worker_thread.finished.connect(self._on_connect_finished)
            self.worker_thread.start()
            
        except ValueError as e:
            self.log_message.emit(f"Configuration error: {e}", "ERROR")
            self.connect_button.setEnabled(True)
            self.connection_failed.emit(str(e))
    
    def _connect_doip(self, config: uiData_Config) -> dict:
        """Connect to DoIP device (runs in worker thread)."""
        try:
            session = DoIPSession(
                host=config.target_ip,
                port=config.target_port,
                source_address=config.source_addr,
                target_address=config.target_addr,
            )
            
            session.connect()
            
            if not session.activate_routing():
                raise RoutingActivationError("Routing activation failed", 0x00)
            
            return {"success": True, "session": session, "config": config, "error": None}
            
        except ConnectionError as e:
            return {"success": False, "session": None, "config": config, "error": f"Connection failed: {e}"}
        except RoutingActivationError as e:
            return {"success": False, "session": None, "config": config, "error": f"Routing activation failed: {e}"}
        except Exception as e:
            return {"success": False, "session": None, "config": config, "error": f"Unexpected error: {e}"}
    
    def _on_connect_finished(self, result: dict):
        """Handle connection result (runs in main thread)."""
        self.is_worker_busy = False
        self.connect_button.setEnabled(True)
        
        if result["success"]:
            self.doip_session = result["session"]
            self.is_connected = True
            config = result["config"]
            
            self.log_message.emit(f"✓ TCP connected to {config.target_ip}:{config.target_port}", "INFO")
            self.log_message.emit(f"✓ Routing activated (src: 0x{config.source_addr:04X}, tgt: 0x{config.target_addr:04X})", "INFO")
            
            # Update UI
            self.connect_button.setText("Disconnect")
            self.connect_button.setStyleSheet(
                "QPushButton { background-color: #f44336; color: white; font-weight: bold; }"
            )
            
            # Lock network fields when connected
            self.set_network_fields_readonly(True)
            
            self.connected.emit(self.doip_session)
        else:
            self.log_message.emit(result["error"], "ERROR")
            self.connection_failed.emit(result["error"])
    
    def disconnect(self):
        """Disconnect from device."""
        if self.doip_session and self.doip_session.is_connected():
            try:
                self.log_message.emit("Disconnecting...", "INFO")
                self.doip_session.deactivate_routing()
                self.doip_session.disconnect()
                self.log_message.emit("Disconnected successfully", "INFO")
            except Exception as e:
                self.log_message.emit(f"Error during disconnect: {e}", "ERROR")
            finally:
                self.doip_session = None
        
        self.is_connected = False
        
        # Cleanup worker thread
        self._cleanup_worker_thread()
        
        # Update UI
        self.connect_button.setText("Connect")
        self.connect_button.setStyleSheet(
            "QPushButton { background-color: #4CAF50; color: white; font-weight: bold; }"
        )
        
        # Unlock network fields when disconnected
        self.set_network_fields_readonly(False)
        
        self.disconnected.emit()
    
    # ==================== Config Persistence Methods ====================
    
    def _save_device_config(self, device_key: str, config: uiData_Config):
        """Save device-specific configuration."""
        try:
            device_configs = {}
            if os.path.exists(DEVICES_CONFIG_FILE):
                with open(DEVICES_CONFIG_FILE, "r", encoding="utf-8") as f:
                    device_configs = json.load(f)
            
            # Convert config to dict
            if hasattr(config, "__dict__"):
                config_dict = {k: v for k, v in config.__dict__.items() if not k.startswith('_')}
            else:
                config_dict = dict(config)
            
            device_configs[device_key] = config_dict
            
            with open(DEVICES_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(device_configs, f, indent=2, ensure_ascii=False)
            
            logger.debug(f"Device config saved for {device_key}")
        except Exception as e:
            logger.error(f"Failed to save device config: {e}")
    
    def _save_scanned_device_config(self, device_key: str, device_info: dict):
        """Save scanned device information to config file."""
        try:
            device_configs = {}
            if os.path.exists(DEVICES_CONFIG_FILE):
                with open(DEVICES_CONFIG_FILE, "r", encoding="utf-8") as f:
                    device_configs = json.load(f)
            
            existing_config = device_configs.get(device_key, {})
            
            scanned_config = {
                'interface': existing_config.get('interface', ''),
                'source_ip': device_info.get('source_ip', existing_config.get('source_ip', '')),
                'source_port': existing_config.get('source_port', 13400),
                'source_addr': existing_config.get('source_addr', 0x0E80),
                'target_ip': device_info['ip'],
                'target_port': device_info['port'],
                'target_addr': existing_config.get('target_addr', device_info['logical_addr']),
                'mac_address': device_info.get('mac_address', ''),
                'vin': device_info.get('vin', ''),
                'gid': device_info.get('gid', '')
            }
            
            device_configs[device_key] = scanned_config
            
            with open(DEVICES_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(device_configs, f, indent=2, ensure_ascii=False)
            
            logger.debug(f"Scanned device config saved for {device_key}")
        except Exception as e:
            logger.error(f"Failed to save scanned device config: {e}")
    
    def _load_device_config(self, device_key: str) -> Optional[dict]:
        """Load device-specific configuration."""
        try:
            if not os.path.exists(DEVICES_CONFIG_FILE):
                return None
            
            with open(DEVICES_CONFIG_FILE, "r", encoding="utf-8") as f:
                device_configs = json.load(f)
            
            return device_configs.get(device_key, None)
        except Exception as e:
            logger.error(f"Failed to load device config: {e}")
            return None
    
    def load_last_connection(self):
        """Load first saved device config if exists."""
        try:
            if not os.path.exists(DEVICES_CONFIG_FILE):
                return
            
            with open(DEVICES_CONFIG_FILE, "r", encoding="utf-8") as f:
                device_configs = json.load(f)
            
            # Get first device config
            for key, config in device_configs.items():
                if not key.startswith('_'):
                    self._populate_ui_from_config(config)
                    logger.info(f"Loaded last connection: {key}")
                    break
        except Exception as e:
            logger.error(f"Failed to load last connection: {e}")
    
    # ==================== Utility Methods ====================
    
    def get_config(self) -> uiData_Config:
        """Get configuration from UI fields."""
        config = {}
        
        config['interface'] = self.interface_combo.currentText()
        
        config['source_ip'] = self.source_ip_edit.text().strip()
        if not config['source_ip']:
            raise ValueError("Source IP is required")
        
        source_port = self.source_port_edit.text().strip()
        if not source_port:
            raise ValueError("Source port is required")
        try:
            config['source_port'] = int(source_port)
        except ValueError:
            raise ValueError("Source port must be a valid number")
        
        config['target_ip'] = self.target_ip_edit.text().strip()
        if not config['target_ip']:
            raise ValueError("Target IP is required")
        
        target_port = self.target_port_edit.text().strip()
        if not target_port:
            raise ValueError("Target port is required")
        try:
            config['target_port'] = int(target_port)
        except ValueError:
            raise ValueError("Target port must be a valid number")
        
        source_addr = self.source_addr_edit.text().strip()
        if not source_addr:
            raise ValueError("Source address is required")
        try:
            config['source_addr'] = int(source_addr, 16) if source_addr.startswith('0x') else int(source_addr)
        except ValueError:
            raise ValueError("Source address must be a valid hex number")
        
        target_addr = self.target_addr_edit.text().strip()
        if not target_addr:
            raise ValueError("Target address is required")
        try:
            config['target_addr'] = int(target_addr, 16) if target_addr.startswith('0x') else int(target_addr)
        except ValueError:
            raise ValueError("Target address must be a valid hex number")
        
        config['mac_address'] = self.mac_edit.text().strip()
        
        return uiData_Config(
            interface=config['interface'],
            source_ip=config['source_ip'],
            source_port=config['source_port'],
            target_ip=config['target_ip'],
            target_port=config['target_port'],
            source_addr=config['source_addr'],
            target_addr=config['target_addr'],
            mac_address=config['mac_address']
        )
    
    def get_session(self) -> Optional[DoIPSession]:
        """Get current DoIP session."""
        return self.doip_session
    
    def is_device_connected(self) -> bool:
        """Check if device is connected."""
        return self.is_connected and self.doip_session is not None
