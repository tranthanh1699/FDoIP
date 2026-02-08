"""Main window for DoIP UDS Diagnostic Tool."""

import sys
from datetime import datetime
from typing import Optional
from collections import deque
from PyQt6.QtWidgets import QApplication, QMainWindow, QMessageBox, QFileDialog
from PyQt6.QtCore import pyqtSignal

from .ui_mainwindow import Ui_MainWindow
from .ui_data import uiData_Config, uiData_udsMessage, uiData
import os

from utils.logger import get_logger
from utils.config import DATA_DIR, SECA_TOOL_DIR

from .threading import WorkerThread
from .log_manager import LogManager
from .connection_manager import ConnectionManager
from .message_manager import MessageManager
from .automation_manager import AutomationManager
from .security_manager import SecurityManager

from fdoip import (
    DoIPSession,
    DiagnosticNackError,
    RoutingActivationError,
    DoIPProtocolError,
)

logger = get_logger(__name__)

class MainWindow(QMainWindow):
    """Main application window for DoIP UDS testing."""
    
    # Signals for communication
    connect_requested = pyqtSignal(uiData_Config)
    send_requested    = pyqtSignal(bytes)
    
    def __init__(self):
        """Initialize main window."""
        super().__init__()
        
        # Setup UI from designer file
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)
        
        # Message queue system (FIFO queue for sequential sending)
        self.send_queue      = deque()  # Queue of (uds_bytes, description) tuples
        self.is_sending_busy = False    # Flag to track if a send is in progress
        
        # Worker thread for general tasks
        self.worker_thread: Optional[WorkerThread] = None
        self.is_worker_busy = False
        
        # Initialize UI components
        self._init_ui()
        
        # Initialize log manager (must be after UI setup)
        self.log_manager = LogManager(
            text_edit         = self.ui.textEdit_log,
            filter_checkboxes = {
                "INFO"   : self.ui.checkBox_filter_INFO,
                "SEND"   : self.ui.checkBox_filter_SEND,
                "RECV"   : self.ui.checkBox_filter_RECV,
                "ERROR"  : self.ui.checkBox_filter_ERROR,
                "WARNING": self.ui.checkBox_filter_WARNING
            },
            auto_scroll_checkbox = self.ui.checkBox_auto_scroll_log,
            auto_save_checkbox   = self.ui.checkBox_auto_save_log,
            log_path_line_edit   = self.ui.lineEdit_log_path
        )
        
        # Initialize connection manager (must be after UI setup)
        self.connection_manager = ConnectionManager(
            scan_button      = self.ui.pushButton_scan,
            connect_button   = self.ui.pushButton_connect,
            interface_combo  = self.ui.comboBox_interface,
            source_ip_edit   = self.ui.lineEdit_source_ip,
            source_port_edit = self.ui.lineEdit_source_port,
            target_ip_edit   = self.ui.lineEdit_target_ip,
            target_port_edit = self.ui.lineEdit_target_port,
            source_addr_edit = self.ui.lineEdit_source_addr,
            target_addr_edit = self.ui.lineEdit_target_addr,
            mac_edit         = self.ui.lineEdit_mac
        )
        
        # Connect connection_manager signals
        self.connection_manager.log_message.connect(self.log_manager.log_message)
        self.connection_manager.connected.connect(self._on_connected)
        self.connection_manager.disconnected.connect(self._on_disconnected)
        self.connection_manager.connection_failed.connect(self._on_connection_failed)
        
        # Initialize message manager (must be after UI setup)
        self.message_manager = MessageManager(
            message_table              = self.ui.tableWidget_messages,
            add_button                 = self.ui.pushButton_add_message,
            edit_button                = self.ui.pushButton_edit_message,
            delete_button              = self.ui.pushButton_delete_message,
            send_sequence_button       = self.ui.pushButton_send_sequence,
            default_session_button     = self.ui.pushButton_default_session,
            extended_session_button    = self.ui.pushButton_extended_session,
            programming_session_button = self.ui.pushButton_programming_session,
            tester_present_button      = self.ui.pushButton_tester_present,
            keep_session_checkbox      = self.ui.checkBox_keep_session,
            security_unlock_button     = self.ui.pushButton_security_unlock,
            security_level_combo       = self.ui.comboBox_security_level,
            is_connected_callback      = self.connection_manager.is_device_connected,
            is_busy_callback           = lambda: self.is_sending_busy or self.is_worker_busy or len(self.send_queue) > 0
        )
        
        # Connect message_manager signals
        self.message_manager.log_message.connect(self.log_manager.log_message)
        self.message_manager.send_message.connect(self._queue_and_send_uds)
        
        # Initialize security manager
        self.security_manager = SecurityManager()
        self.security_manager.log_message.connect(self._handle_security_log)
        self.security_manager.send_message.connect(self._queue_and_send_uds)
        
        # Initialize automation manager (must be after UI setup)
        self.automation_manager = AutomationManager(
            automation_table    = self.ui.tableWidget_automation,
            add_button          = self.ui.pushButton_add_test,
            edit_button         = self.ui.pushButton_edit_test,
            delete_button       = self.ui.pushButton_delete_test,
            import_button       = self.ui.pushButton_import_tests,
            export_button       = self.ui.pushButton_export_tests,
            run_sequence_button = self.ui.pushButton_run_sequence,
            clear_results_button= self.ui.pushButton_clear_results,
            is_connected_callback = self.connection_manager.is_device_connected,
            is_busy_callback    = lambda: self.is_sending_busy or self.is_worker_busy or len(self.send_queue) > 0
        )
        
        # Connect automation_manager signals
        self.automation_manager.log_message.connect(self.log_manager.log_message)
        self.automation_manager.send_message.connect(self._queue_and_send_uds)
        
        # Set auto-scroll checkbox initial state
        self.ui.checkBox_auto_scroll_log.setChecked(True)
        
        # Connect signals
        self._connect_signals()

        # Load message library
        self.message_manager.load_messages()
        
        # Load automation tests
        self.automation_manager.load_automation_tests()
        
        # Load last connection config if exists
        self.connection_manager.load_last_connection()
        
    def _init_ui(self):
        """Initialize UI components."""
        # Set default addresses
        self.ui.lineEdit_source_addr.setText("0x0E80")
        self.ui.lineEdit_target_addr.setText("0x1234")
        
        # Disable send button initially
        self.ui.pushButton_send.setEnabled(False)
        
        # Add status
        self.statusBar().showMessage("Ready")
        
    def _connect_signals(self):
        """Connect UI signals to slots."""
        # Connection manager signals are already connected in __init__
        # Message manager signals are already connected in __init__
        
        # UI action buttons
        self.ui.pushButton_send.clicked.connect(self.on_send_clicked)
        self.ui.pushButton_clear.clicked.connect(self.on_clear_clicked)
        
        # Menu actions
        self.ui.actionSave_Log.triggered.connect(self.on_save_log)
        self.ui.actionExit.triggered.connect(self.close)
        self.ui.actionAbout.triggered.connect(self.on_about)
        
        # Log auto-save controls (delegate to log_manager)
        self.ui.checkBox_auto_scroll_log.toggled.connect(self.log_manager.on_auto_scroll_toggled)
        self.ui.checkBox_auto_save_log.toggled.connect(self.log_manager.on_auto_save_toggled)
        self.ui.pushButton_browse_log.clicked.connect(lambda: self.log_manager.on_browse_log_path(self))
    
    # ========== Connection State Handlers ==========
    
    def _on_connected(self, session):
        """Handle successful connection."""
        # Session is managed by connection_manager
        self.set_connected(True)
        self.statusBar().showMessage("Connected")
    
    def _on_disconnected(self):
        """Handle disconnection."""
        # Session is managed by connection_manager
        
        # Clear send queue and reset busy flags
        self.send_queue.clear()
        self.is_sending_busy = False
        
        # Clear automation pending tests queue
        self.automation_manager.clear_pending_tests()
        
        # Cleanup worker thread
        WorkerThread.cleanup_thread(self.worker_thread)
        self.worker_thread  = None
        self.is_worker_busy = False
        
        # Close log file if open
        self.log_manager.close_log_file()
        
        # Stop all periodic timers and keep session
        self.message_manager.stop_all_periodic_timers()
        
        self.set_connected(False)
        self.statusBar().showMessage("Disconnected")
    
    def _on_connection_failed(self, error_msg: str):
        """Handle connection failure."""
        QMessageBox.critical(self, "Connection Error", error_msg)
        self.statusBar().showMessage("Connection failed")
    
    def on_send_clicked(self):
        """Handle send button click."""
        if not self.connection_manager.is_device_connected():
            self.log_error("Not connected to device")
            return
            
        try:
            # Get message from UI input field
            uds_data = self.get_uds_message()
            
            # Queue and send
            self._queue_and_send_uds(uds_data.uds_message, "Manual Send")
            
        except ValueError as e:
            self.log_error(f"Invalid UDS message: {e}")
            
    def on_clear_clicked(self):
        """Handle clear button click."""
        self.log_manager.clear_log()
        
    def on_save_log(self):
        """Save log to file."""
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save Log", "", "Text Files (*.txt);;All Files (*)"
        )
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.log_manager.get_log_text())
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

    def get_uds_message(self) -> uiData_udsMessage:
        """
        Get UDS message from UI input field.
        
        Returns:
            uiData_udsMessage instance
            
        Raises:
            ValueError: If message format is invalid
        """
        message_text = self.ui.lineEdit_uds_message.text().strip()
        
        if not message_text:
            raise ValueError("UDS message cannot be empty")
        
        # Use class method to build from hex string
        return uiData_udsMessage.from_hex_string(message_text)
        
    def set_connected(self, connected: bool):
        """
        Update UI based on connection state.
        Connection state is managed by ConnectionManager.
        
        Args:
            connected: Connection status
        """
        if connected:
            self.ui.pushButton_send.setEnabled(True)
            self.message_manager.set_diagnostic_buttons_enabled(True)
            # Network fields are locked by ConnectionManager
        else:
            self.ui.pushButton_send.setEnabled(False)
            self.message_manager.set_diagnostic_buttons_enabled(False)
            # Network fields are unlocked by ConnectionManager
            self.statusBar().showMessage("Disconnected")
            
    def log_message(self, message: str, msg_type: str = "INFO"):
        """Delegate to log_manager."""
        self.log_manager.log_message(message, msg_type)
        
    def log_received_message(self, data: bytes):
        """Delegate to log_manager."""
        self.log_manager.log_received_message(data)
        
    def log_error(self, error: str):
        """Delegate to log_manager."""
        self.log_manager.log_error(error)
        
    def log_warning(self, warning: str):
        """Delegate to log_manager."""
        self.log_manager.log_warning(warning)

    def _send_uds(self, uds_bytes: bytes) -> dict:
        """Send UDS message and receive response (runs in worker thread)."""
        try:
            session = self.connection_manager.get_session()
            if not session or not session.is_connected():
                return {"success": False, "error": "Not connected"}
            
            # Send diagnostic message
            session.send_diagnostic(uds_bytes)
            
            # Receive response
            response = session.recv_diagnostic_response()
            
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
    
    # ==================== Unified Message Sending Methods ====================

    def _on_send_finished(self, result: dict):
        """Handle send result (runs in main thread)."""
        self.ui.pushButton_send.setEnabled(True)
        
        if result["success"]:
            # Log response
            data    = result["response"]
            hex_str = ' '.join(f'{b:02X}' for b in data)
            self.log_message(f"RX: {hex_str}", "RECV")
            self.log_message(f"   From: 0x{result['src_addr']:04X} → To: 0x{result['tgt_addr']:04X}", "INFO")
            
            # Parse response type
            if len(data) > 0:
                if data[0] == 0x7F and len(data) >= 3:
                    self.log_warning(f"   Negative Response (NRC: 0x{data[2]:02X})")
                else:
                    self.log_message(f"   Positive Response (Service: 0x{data[0]:02X})", "INFO")
            
            # Notify automation manager of response for validation
            self.automation_manager.on_response_received(data)
        else:
            self.log_error(result["error"])
            
            # Fatal errors require disconnect
            if result.get("fatal", False):
                self.log_warning("Connection lost, disconnecting...")
                self.connection_manager.disconnect()

    def _queue_and_send_uds(self, uds_bytes: bytes, description: str = "UDS Message"):
        """
        Queue UDS message for sending. If no send is in progress, send immediately.
        This ensures only one message is sent at a time (MCU limitation).
        
        Args:
            uds_bytes: UDS message bytes to send
            description: Description for logging
        """
        if not self.connection_manager.is_device_connected():
            self.log_error("Not connected to device")
            return
        
        # Add to queue
        self.send_queue.append((uds_bytes, description))
        
        # Process queue if not busy
        self._process_send_queue()
    
    def _process_send_queue(self):
        """
        Process the send queue. Send next message if not busy.
        """
        if self.is_sending_busy or self.is_worker_busy:
            # Already sending or worker busy, will process queue when finished
            logger.debug("Skip process_send_queue: busy")
            return
        
        if not self.send_queue:
            # Queue is empty
            return
        
        if not self.connection_manager.is_device_connected():
            # Clear queue if disconnected
            self.send_queue.clear()
            self.log_error("Queue cleared: Not connected")
            return
        
        # Get next message from queue
        uds_bytes, description = self.send_queue.popleft()
        
        # Mark as busy
        self.is_sending_busy = True
        self.is_worker_busy  = True
        
        # Log
        hex_str = ' '.join(f'{b:02X}' for b in uds_bytes)
        self.log_message(f"Sending {description}: {hex_str}", "SEND")
        
        # Cleanup old worker
        WorkerThread.cleanup_thread(self.worker_thread)
        self.worker_thread  = None
        self.is_worker_busy = False
        
        # Send in worker thread
        self.worker_thread = WorkerThread(self._send_uds, uds_bytes)
        self.worker_thread.finished.connect(self._on_queued_send_finished)
        self.worker_thread.start()
    
    def _on_queued_send_finished(self, result: dict):
        """
        Handle queued send result. Process next message in queue.
        
        Args:
            result: Send result dict with 'success', 'response', 'error' keys
        """
        # Mark as not busy
        self.is_sending_busy = False
        self.is_worker_busy = False
        
        if result["success"]:
            response     = result["response"]
            response_hex = ' '.join(f'{b:02X}' for b in response)
            self.log_message(f"RX: {response_hex}", "RECV")
            self.log_message(f"   From: 0x{result['src_addr']:04X} → To: 0x{result['tgt_addr']:04X}", "INFO")
            
            # Parse response type
            if len(response) > 0:
                if response[0] == 0x7F and len(response) >= 3:
                    self.log_warning(f"   Negative Response (NRC: 0x{response[2]:02X})")
                else:
                    self.log_message(f"   Positive Response (Service: 0x{response[0]:02X})", "INFO")
            
            # Check if this is security access response (service 0x67 = 0x27 + 0x40)
            if len(response) >= 2 and response[0] == 0x67:
                self.security_manager.handle_response(response)
            # Also handle negative response for service 0x27
            elif len(response) >= 3 and response[0] == 0x7F and response[1] == 0x27:
                self.security_manager.handle_response(response)
            
            # Notify automation manager of response for validation
            self.automation_manager.on_response_received(response)
        else:
            self.log_error(f"Send failed: {result['error']}")
            
            # Abort security flow if active
            self.security_manager.abort_if_active()
            
            # On error, clear the queue to prevent cascading failures
            if self.send_queue:
                queue_size = len(self.send_queue)
                self.send_queue.clear()
                self.log_warning(f"Cleared {queue_size} pending message(s) from queue due to error")
            
            # Fatal errors require disconnect
            if result.get("fatal", False):
                self.log_warning("Connection lost, disconnecting...")
                self.connection_manager.disconnect()
                return
        
        # Process next message in queue (if any)
        self._process_send_queue()
    
    def _handle_security_log(self, message: str, msg_type: str):
        """Handle log messages from security manager."""
        # Check for internal signal to start security unlock
        if msg_type == "INTERNAL" and message.startswith("security_unlock_requested:"):
            level_hex = message.split(":")[1]
            level = int(level_hex, 16)
            self.security_manager.start_unlock(level)
        else:
            # Normal log message
            self.log_manager.log_message(message, msg_type)

    def get_ui_data(self) -> uiData:
        """
        Extract all current data on the UI screen including all config and uds message input
        """
        try:
            config = self.connection_manager.get_config()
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
            is_connected   = self.connection_manager.is_device_connected(),
            interface_list = [self.ui.comboBox_interface.itemText(i) for i in range(self.ui.comboBox_interface.count())]
        )
    
    # ==================== Log Auto-Save Methods ====================
    # All log control methods have been moved to LogManager

def run():
    """Run the application."""
    app = QApplication(sys.argv)
    # Set application metadata
    app.setApplicationName("FDoIP")
    app.setApplicationVersion("V1.0.0")

    window = MainWindow()
    window.show()

    # Cleanup on close
    def on_close_event(event):
        # Cleanup worker thread
        WorkerThread.cleanup_thread(window.worker_thread)
        window.worker_thread  = None
        window.is_worker_busy = False
        
        # Close log file if open
        window.log_manager.close_log_file()
        
        # Config is auto-saved by ConnectionManager on connect
        # No need to save again on close
        
        event.accept()
    window.closeEvent = on_close_event

    sys.exit(app.exec())