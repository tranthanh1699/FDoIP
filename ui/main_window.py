"""Main window for DoIP UDS Diagnostic Tool."""

import sys
from datetime import datetime
from typing import Dict, Optional, List
from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QTextCursor, QColor

from ui_mainwindow import Ui_MainWindow


class MainWindow(QMainWindow):
    """Main application window for DoIP UDS testing."""
    
    # Signals for communication
    scan_requested = pyqtSignal()
    connect_requested = pyqtSignal(dict)
    send_requested = pyqtSignal(bytes)
    
    def __init__(self):
        """Initialize main window."""
        super().__init__()
        
        # Setup UI from designer file
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        
        # Connection state
        self.is_connected = False
        
        # Initialize UI components
        self._init_ui()
        
        # Connect signals
        self._connect_signals()
        
    def _init_ui(self):
        """Initialize UI components."""
        # Set default values
        self.ui.lineEdit_source_port.setText("13400")
        self.ui.lineEdit_target_port.setText("13400")
        self.ui.lineEdit_source_addr.setText("0x0E80")
        self.ui.lineEdit_target_addr.setText("0x1234")
        
        # Disable send button initially
        self.ui.pushButton_send.setEnabled(False)
        
        # Add status
        self.statusBar().showMessage("Ready")
        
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
        
    def on_scan_clicked(self):
        """Handle scan button click."""
        self.log_message("Scanning network interfaces...", "INFO")
        self.scan_requested.emit()
        
    def on_connect_clicked(self):
        """Handle connect button click."""
        if self.is_connected:
            # Disconnect
            self.disconnect_device()
        else:
            # Connect
            try:
                config = self.get_config()
                self.log_message(f"Connecting to {config['target_ip']}:{config['target_port']}...", "INFO")
                self.connect_requested.emit(config)
            except ValueError as e:
                QMessageBox.warning(self, "Invalid Configuration", str(e))
                
    def on_send_clicked(self):
        """Handle send button click."""
        try:
            uds_message = self.get_uds_message()
            if uds_message:
                hex_str = ' '.join(f'{b:02X}' for b in uds_message)
                self.log_message(f"TX: {hex_str}", "SEND")
                self.send_requested.emit(uds_message)
            else:
                QMessageBox.warning(self, "Invalid Input", "Please enter a valid UDS message in hex format.")
        except ValueError as e:
            QMessageBox.warning(self, "Invalid Message", str(e))
            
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
        
    def get_config(self) -> Dict[str, any]:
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
        
        return config
        
    def get_uds_message(self) -> bytes:
        """
        Get UDS message from UI and convert to bytes.
        
        Returns:
            bytes: UDS message as bytes
            
        Raises:
            ValueError: If message format is invalid
        """
        message_text = self.ui.lineEdit_uds_message.text().strip()
        
        if not message_text:
            raise ValueError("UDS message is empty")
            
        # Remove common separators and convert to bytes
        message_text = message_text.replace(' ', '').replace(',', '').replace('-', '').replace('0x', '')
        
        if len(message_text) % 2 != 0:
            raise ValueError("UDS message must have even number of hex characters")
            
        try:
            message_bytes = bytes.fromhex(message_text)
        except ValueError:
            raise ValueError("UDS message contains invalid hex characters")
            
        return message_bytes
        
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
            self.statusBar().showMessage("Connected")
            self.log_message("Connected successfully", "INFO")
        else:
            self.ui.pushButton_connect.setText("Connect")
            self.ui.pushButton_connect.setStyleSheet(
                "QPushButton { background-color: #4CAF50; color: white; font-weight: bold; }"
            )
            self.ui.pushButton_send.setEnabled(False)
            self.statusBar().showMessage("Disconnected")
            self.log_message("Disconnected", "INFO")
            
    def disconnect_device(self):
        """Disconnect from device."""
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
            "INFO": "#808080",    # Gray
            "SEND": "#2196F3",    # Blue
            "RECV": "#4CAF50",    # Green
            "ERROR": "#f44336",   # Red
            "WARNING": "#FF9800"  # Orange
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


def main():
    """Run the application."""
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
