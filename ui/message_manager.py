"""Message and Diagnostic Operations Manager for DoIP UDS Tool.

This module manages:
- Message library (load/save/CRUD operations)
- Message table UI
- Diagnostic operations (session control, tester present, security access)
- Periodic message sending
- Sequential message sending
"""

import os
import json
from typing import Optional, Callable
from PyQt6.QtWidgets import (
    QTableWidget, QPushButton, QCheckBox, QSpinBox, QComboBox,
    QTableWidgetItem, QDialog, QWidget, QHBoxLayout, QMessageBox
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject

from .message_dialog import MessageDialog
from .ui_data import uiData_udsMessage
from utils.logger import get_logger
from utils.config import (
    MESSAGE_FILE,
    PERIODIC_SEND_STEP_MS,
    COL_WIDTH_SEND_BTN,
    COL_WIDTH_SEQ_CHECK,
    COL_WIDTH_NAME,
    COL_WIDTH_PERIODIC_CHECK,
    COL_WIDTH_PERIOD_SPIN
)

logger = get_logger(__name__)


class MessageManager(QObject):
    """Manager for message library and diagnostic operations.
    
    This class handles all message-related functionality:
    - Message library management (load/save/edit)
    - Message table UI operations
    - Diagnostic quick commands (session control, tester present)
    - Periodic message sending with timers
    - Sequential message sending
    - Keep session alive functionality
    
    Signals:
        log_message: Emitted when a log message should be displayed
        send_message: Emitted when a UDS message should be sent (bytes, description)
    """
    
    # Signals
    log_message  = pyqtSignal(str, str)    # message, type (INFO/ERROR/WARNING)
    send_message = pyqtSignal(bytes, str)  # uds_bytes, description
    
    def __init__(
        self,
        message_table             : QTableWidget,
        add_button                : QPushButton,
        edit_button               : QPushButton,
        delete_button             : QPushButton,
        send_sequence_button      : QPushButton,
        default_session_button    : QPushButton,
        extended_session_button   : QPushButton,
        programming_session_button: QPushButton,
        tester_present_button     : QPushButton,
        keep_session_checkbox     : QCheckBox,
        security_unlock_button    : QPushButton,
        security_level_combo      : QComboBox,
        is_connected_callback     : Callable[[], bool],
        is_busy_callback          : Callable[[], bool]
    ):
        """Initialize message manager.
        
        Args:
            message_table: QTableWidget for message library
            add_button: Button to add new message
            edit_button: Button to edit selected message
            delete_button: Button to delete message(s)
            send_sequence_button: Button to send sequence
            default_session_button: Button for default session (10 01)
            extended_session_button: Button for extended session (10 03)
            programming_session_button: Button for programming session (10 02)
            tester_present_button: Button for tester present (3E 00)
            keep_session_checkbox: Checkbox to enable/disable keep session
            security_unlock_button: Button to start security unlock
            security_level_combo: Combo box for security level selection
            is_connected_callback: Function to check if device is connected
            is_busy_callback: Function to check if send operation is busy
        """
        super().__init__()
        
        # UI widgets
        self.message_table              = message_table
        self.add_button                 = add_button
        self.edit_button                = edit_button
        self.delete_button              = delete_button
        self.send_sequence_button       = send_sequence_button
        self.default_session_button     = default_session_button
        self.extended_session_button    = extended_session_button
        self.programming_session_button = programming_session_button
        self.tester_present_button      = tester_present_button
        self.keep_session_checkbox      = keep_session_checkbox
        self.security_unlock_button     = security_unlock_button
        self.security_level_combo       = security_level_combo
        
        # Callbacks
        self.is_connected = is_connected_callback
        self.is_busy      = is_busy_callback
        
        # Message library storage
        self.messages = []
        
        # Periodic message timers {row: QTimer}
        self.periodic_timers = {}
        
        # Keep session timer
        self.keep_session_timer = QTimer()
        self.keep_session_timer.setInterval(2000)  # Send 3E 00 every 2 seconds
        self.keep_session_timer.timeout.connect(self._send_tester_present_auto)
        
        # Connect signals
        self._connect_signals()
        
        # Setup table columns
        self._setup_message_table_columns()
    
    def _connect_signals(self):
        """Connect UI signals to slots."""
        # Message library buttons
        self.add_button.clicked.connect(self.on_add_message)
        self.edit_button.clicked.connect(self.on_edit_message)
        self.delete_button.clicked.connect(self.on_delete_message)
        self.send_sequence_button.clicked.connect(self.on_send_sequence)
        
        # Diagnostic operation buttons
        self.default_session_button.clicked.connect(self.on_default_session)
        self.extended_session_button.clicked.connect(self.on_extended_session)
        self.programming_session_button.clicked.connect(self.on_programming_session)
        self.tester_present_button.clicked.connect(self.on_tester_present)
        self.keep_session_checkbox.toggled.connect(self.on_keep_session_toggled)
        self.security_unlock_button.clicked.connect(self.on_security_unlock)
        
        # Table events
        self.message_table.cellClicked.connect(self.on_message_cell_clicked)
        self.message_table.itemChanged.connect(self.on_message_item_changed)
        self.message_table.model().rowsMoved.connect(self.on_messages_reordered)
    
    def _setup_message_table_columns(self):
        """Setup message table column widths and resize modes."""
        from PyQt6.QtWidgets import QHeaderView
        header = self.message_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)  # Send button
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)  # Seq checkbox
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)  # Message (hex)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)  # Name
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)  # Periodic checkbox
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)  # Period spinbox
        header.resizeSection(0, COL_WIDTH_SEND_BTN)
        header.resizeSection(1, COL_WIDTH_SEQ_CHECK)
        header.resizeSection(3, COL_WIDTH_NAME)
        header.resizeSection(4, COL_WIDTH_PERIODIC_CHECK)
        header.resizeSection(5, COL_WIDTH_PERIOD_SPIN)
    
    def set_diagnostic_buttons_enabled(self, enabled: bool):
        """Enable or disable all diagnostic operation buttons.
        
        Args:
            enabled: True to enable buttons, False to disable
        """
        self.default_session_button.setEnabled(enabled)
        self.extended_session_button.setEnabled(enabled)
        self.programming_session_button.setEnabled(enabled)
        self.tester_present_button.setEnabled(enabled)
        self.keep_session_checkbox.setEnabled(enabled)
        self.security_unlock_button.setEnabled(enabled)
        
        # Stop keep session if disabling
        if not enabled and self.keep_session_timer.isActive():
            self.keep_session_timer.stop()
            self.keep_session_checkbox.setChecked(False)
    
    def stop_all_periodic_timers(self):
        """Stop all periodic message timers."""
        for timer in self.periodic_timers.values():
            timer.stop()
            timer.deleteLater()
        self.periodic_timers.clear()
        logger.debug("Stopped all periodic timers")
    
    # ==================== Message Library Methods ====================
    
    def load_messages(self):
        """Load message templates from file."""
        if not os.path.exists(MESSAGE_FILE):
            self._create_default_messages()
            return
        
        try:
            with open(MESSAGE_FILE, "r", encoding="utf-8") as f:
                self.messages = json.load(f)
            
            self._populate_message_table(self.messages)
            logger.info(f"Loaded {len(self.messages)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to load messages: {e}")
            self._create_default_messages()
    
    def save_messages(self):
        """Save message templates to file."""
        try:
            with open(MESSAGE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.messages, f, indent=2)
            
            logger.debug(f"Saved {len(self.messages)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to save messages: {e}")
    
    def _create_default_messages(self):
        """Create default message templates."""
        self.messages = [
            {
                "name"       : "Read VIN",
                "message"    : "22 F1 90",
                "description": "Read Vehicle Identification Number (DID F190)"
            },
            {
                "name"       : "Read ECU Serial Number",
                "message"    : "22 F1 8C",
                "description": "Read ECU Serial Number (DID F18C)"
            },
            {
                "name"       : "Read ECU Software Version",
                "message"    : "22 F1 95",
                "description": "Read ECU Software Version Number (DID F195)"
            },
            {
                "name"       : "Tester Present",
                "message"    : "3E 00",
                "description": "Keep session alive"
            },
            {
                "name"       : "Read DTCs",
                "message"    : "19 02 AF",
                "description": "Read DTC by status mask (0xAF)"
            },
        ]
        
        self._populate_message_table(self.messages)
        self.save_messages()
    
    def _populate_message_table(self, messages):
        """Populate message table with 6 columns."""
        self.message_table.setRowCount(0)
        
        for message in messages:
            row = self.message_table.rowCount()
            self.message_table.insertRow(row)
            
            # Column 0: Send button
            btn_send = QPushButton("►")
            btn_send.setMaximumWidth(40)
            btn_send.setMaximumHeight(25)
            btn_send.setStyleSheet("QPushButton { background-color: #2196F3; color: white; font-weight: bold; font-size: 10px; padding: 2px; }")
            btn_send.clicked.connect(lambda checked, r=row: self._send_message_from_row(r))
            self.message_table.setCellWidget(row, 0, btn_send)
            
            # Column 1: Sequence selection checkbox
            chk_widget   = QWidget()
            chk_layout   = QHBoxLayout(chk_widget)
            chk_sequence = QCheckBox()
            chk_sequence.setChecked(False)
            chk_layout.addWidget(chk_sequence)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_layout.setContentsMargins(0, 0, 0, 0)
            self.message_table.setCellWidget(row, 1, chk_widget)
            
            # Column 2: Message (hex) - editable
            item_msg = QTableWidgetItem(message.get("message", ""))
            item_msg.setFlags(item_msg.flags() | Qt.ItemFlag.ItemIsEditable)
            self.message_table.setItem(row, 2, item_msg)
            
            # Column 3: Name (optional) - editable
            item_name = QTableWidgetItem(message.get("name", ""))
            item_name.setFlags(item_name.flags() | Qt.ItemFlag.ItemIsEditable)
            self.message_table.setItem(row, 3, item_name)
            
            # Column 4: Periodic checkbox
            chk_periodic_widget = QWidget()
            chk_periodic_layout = QHBoxLayout(chk_periodic_widget)
            chk_periodic        = QCheckBox()
            periodic            = message.get("periodic", False)
            chk_periodic.setChecked(periodic)
            chk_periodic.toggled.connect(lambda checked, r=row: self._on_periodic_toggled(r, checked))
            chk_periodic_layout.addWidget(chk_periodic)
            chk_periodic_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_periodic_layout.setContentsMargins(0, 0, 0, 0)
            self.message_table.setCellWidget(row, 4, chk_periodic_widget)
            
            # Column 5: Period spinbox
            spin_period = QSpinBox()
            spin_period.setRange(50, 10000)
            spin_period.setSingleStep(PERIODIC_SEND_STEP_MS)
            spin_period.setValue(message.get("period_ms", 200))
            spin_period.setSuffix(" ms")
            spin_period.valueChanged.connect(lambda value, s=spin_period: self._round_spinbox_value(s, value))
            self.message_table.setCellWidget(row, 5, spin_period)
            
            # Start periodic timer if needed
            if periodic:
                self._start_periodic_timer(row)
        
        self._resize_message_table_columns()
    
    def _resize_message_table_columns(self):
        """Resize message table columns."""
        self.message_table.horizontalHeader().setStretchLastSection(False)
    
    def on_add_message(self):
        """Handle add message button click."""
        dialog = MessageDialog()
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            self.messages.append(data)
            
            # Add to table
            row = self.message_table.rowCount()
            self.message_table.insertRow(row)
            
            # Column 0: Send button
            btn_send = QPushButton("►")
            btn_send.setMaximumWidth(40)
            btn_send.setMaximumHeight(25)
            btn_send.setStyleSheet("QPushButton { background-color: #2196F3; color: white; font-weight: bold; font-size: 10px; padding: 2px; }")
            btn_send.clicked.connect(lambda checked, r=row: self._send_message_from_row(r))
            self.message_table.setCellWidget(row, 0, btn_send)
            
            # Column 1: Sequence checkbox
            chk_widget   = QWidget()
            chk_layout   = QHBoxLayout(chk_widget)
            chk_sequence = QCheckBox()
            chk_sequence.setChecked(False)
            chk_layout.addWidget(chk_sequence)
            chk_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_layout.setContentsMargins(0, 0, 0, 0)
            self.message_table.setCellWidget(row, 1, chk_widget)
            
            # Column 2: Message
            item_msg = QTableWidgetItem(data.get("message", ""))
            item_msg.setFlags(item_msg.flags() | Qt.ItemFlag.ItemIsEditable)
            self.message_table.setItem(row, 2, item_msg)
            
            # Column 3: Name
            item_name = QTableWidgetItem(data.get("name", ""))
            item_name.setFlags(item_name.flags() | Qt.ItemFlag.ItemIsEditable)
            self.message_table.setItem(row, 3, item_name)
            
            # Column 4: Periodic checkbox
            chk_periodic_widget = QWidget()
            chk_periodic_layout = QHBoxLayout(chk_periodic_widget)
            chk_periodic        = QCheckBox()
            periodic            = data.get("periodic", False)
            chk_periodic.setChecked(periodic)
            chk_periodic.toggled.connect(lambda checked, r=row: self._on_periodic_toggled(r, checked))
            chk_periodic_layout.addWidget(chk_periodic)
            chk_periodic_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk_periodic_layout.setContentsMargins(0, 0, 0, 0)
            self.message_table.setCellWidget(row, 4, chk_periodic_widget)
            
            # Column 5: Period spinbox
            spin_period = QSpinBox()
            spin_period.setRange(50, 10000)
            spin_period.setSingleStep(PERIODIC_SEND_STEP_MS)
            spin_period.setValue(data.get("period_ms", 200))
            spin_period.setSuffix(" ms")
            spin_period.setEnabled(periodic)
            spin_period.valueChanged.connect(lambda value, s=spin_period: self._round_spinbox_value(s, value))
            self.message_table.setCellWidget(row, 5, spin_period)
            
            if periodic:
                self._start_periodic_timer(row)
            
            self._resize_message_table_columns()
            self.save_messages()
            self.log_message.emit(f"Added message: {data['name']}", "INFO")
    
    def on_edit_message(self):
        """Handle edit message button click."""
        current_row = self.message_table.currentRow()
        
        if current_row < 0:
            self.log_message.emit("No message selected", "WARNING")
            return
        
        if current_row >= len(self.messages):
            self.log_message.emit("Invalid message index", "ERROR")
            return
        
        current_data = self.messages[current_row]
        dialog = MessageDialog(data=current_data)
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            self.messages[current_row] = data
            
            # Update table
            self.message_table.setItem(current_row, 2, QTableWidgetItem(data["message"]))
            self.message_table.setItem(current_row, 3, QTableWidgetItem(data.get("name", "")))
            
            # Update periodic checkbox
            chk_periodic_widget = self.message_table.cellWidget(current_row, 4)
            if chk_periodic_widget:
                chk_periodic = chk_periodic_widget.findChild(QCheckBox)
                if chk_periodic:
                    chk_periodic.setChecked(data.get("periodic", False))
            
            # Update period spinbox
            spin_period = self.message_table.cellWidget(current_row, 5)
            if spin_period:
                spin_period.setValue(data.get("period_ms", 200))
                spin_period.setEnabled(data.get("periodic", False))
            
            self.save_messages()
            self.log_message.emit(f"Updated message: {data['name']}", "INFO")
    
    def on_delete_message(self):
        """Handle delete message button click."""
        checked_rows = []
        for row in range(self.message_table.rowCount()):
            chk_widget = self.message_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked():
                    checked_rows.append(row)
        
        if not checked_rows:
            current_row = self.message_table.currentRow()
            if current_row < 0:
                self.log_message.emit("No message selected", "WARNING")
                return
            checked_rows = [current_row]
        
        # Get message names
        message_names = []
        for row in checked_rows:
            if row < len(self.messages):
                message_names.append(self.messages[row].get("name", "Unnamed"))
        
        # Delete
        checked_rows.sort(reverse=True)
        for row in checked_rows:
            self._stop_periodic_timer(row)
            if row < len(self.messages):
                self.messages.pop(row)
            self.message_table.removeRow(row)
        
        # Rebuild timers dict
        old_timers = self.periodic_timers.copy()
        self.periodic_timers.clear()
        for old_row, timer in old_timers.items():
            offset = sum(1 for deleted_row in sorted(checked_rows) if deleted_row < old_row)
            new_row = old_row - offset
            if new_row >= 0 and old_row not in checked_rows:
                self.periodic_timers[new_row] = timer
        
        self.save_messages()
        if len(checked_rows) == 1:
            self.log_message.emit(f"Deleted message: {message_names[0]}", "INFO")
        else:
            self.log_message.emit(f"Deleted {len(checked_rows)} messages", "INFO")
    
    def _send_message_from_row(self, row):
        """Send UDS message from a table row."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        
        hex_item = self.message_table.item(row, 2)
        name_item = self.message_table.item(row, 3)
        
        if not hex_item or not hex_item.text().strip():
            self.log_message.emit(f"Empty message at row {row+1}", "ERROR")
            return
        
        hex_str = hex_item.text().strip()
        message_name = name_item.text() if name_item else f"Message {row+1}"
        
        try:
            uds_message = uiData_udsMessage.from_hex_string(hex_str)
            self.send_message.emit(uds_message.uds_message, f"'{message_name}'")
            
            # Start periodic timer if enabled
            chk_periodic_widget = self.message_table.cellWidget(row, 4)
            if chk_periodic_widget:
                chk_periodic = chk_periodic_widget.findChild(QCheckBox)
                if chk_periodic and chk_periodic.isChecked() and row not in self.periodic_timers:
                    self._start_periodic_timer(row)
                    self.log_message.emit(f"Started periodic sending for '{message_name}'", "INFO")
            
        except ValueError as e:
            self.log_message.emit(f"Invalid hex in '{message_name}': {e}", "ERROR")
    
    def on_message_cell_clicked(self, row: int, col: int):
        """Handle message table cell click."""
        if col == 5:  # Period column
            spin_period = self.message_table.cellWidget(row, 5)
            if spin_period and row < len(self.messages):
                self.messages[row]["period_ms"] = spin_period.value()
                
                # Restart timer if periodic is active
                chk_periodic_widget = self.message_table.cellWidget(row, 4)
                if chk_periodic_widget:
                    chk_periodic = chk_periodic_widget.findChild(QCheckBox)
                    if chk_periodic and chk_periodic.isChecked():
                        self._start_periodic_timer(row)
                
                self.save_messages()
    
    def on_message_item_changed(self, item: QTableWidgetItem):
        """Handle message or name edit."""
        if not item:
            return
        
        row = item.row()
        col = item.column()
        
        if col not in [2, 3] or row >= len(self.messages):
            return
        
        new_value = item.text().strip()
        
        if col == 2:  # Message column
            try:
                hex_str = new_value.replace('0x', '').replace('0X', '')
                hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ').replace(' ', '')
                if hex_str and len(hex_str) % 2 == 0:
                    bytes.fromhex(hex_str)
                    self.messages[row]["message"] = new_value
                    self.save_messages()
                    self.log_message.emit(f"Updated message: {new_value}", "INFO")
                else:
                    item.setText(self.messages[row]["message"])
                    self.log_message.emit("Invalid hex format", "WARNING")
            except ValueError:
                item.setText(self.messages[row]["message"])
                self.log_message.emit("Invalid hex format", "WARNING")
        
        elif col == 3:  # Name column
            self.messages[row]["name"] = new_value
            self.save_messages()
            self.log_message.emit(f"Updated name: {new_value}", "INFO")
    
    def on_messages_reordered(self, parent, start, end, destination, row):
        """Handle message table row reorder via drag-drop."""
        # Collect new order based on current table display
        new_messages = []
        for r in range(self.message_table.rowCount()):
            msg_item = self.message_table.item(r, 2)  # Message text column
            if msg_item:
                msg_text = msg_item.text()
                # Find matching message in original list
                for msg in self.messages:
                    if msg["message"] == msg_text and msg not in new_messages:
                        new_messages.append(msg)
                        break
        
        # Update data and repopulate table to restore all widgets
        if new_messages and len(new_messages) == len(self.messages):
            self.messages = new_messages
            self._populate_message_table()  # Repopulate to restore widgets
            self.save_messages()
            self.log_message.emit("Message order updated", "INFO")
        else:
            # If mismatch, restore original order
            self._populate_message_table()
            self.log_message.emit("Failed to reorder messages - restoring original order", "ERROR")
    
    # ==================== Periodic Sending Methods ====================
    
    def _round_spinbox_value(self, spinbox: QSpinBox, value: int):
        """Round spinbox value to nearest step."""
        step = PERIODIC_SEND_STEP_MS
        remainder = value % step
        
        if remainder != 0:
            rounded_value = value + (step - remainder)
            spinbox.blockSignals(True)
            spinbox.setValue(rounded_value)
            spinbox.blockSignals(False)
    
    def _on_periodic_toggled(self, row: int, checked: bool):
        """Handle periodic checkbox toggle."""
        spin_period = self.message_table.cellWidget(row, 5)
        if spin_period:
            spin_period.setEnabled(checked)
        
        if checked:
            self._start_periodic_timer(row)
        else:
            self._stop_periodic_timer(row)
        
        if row < len(self.messages):
            self.messages[row]["periodic"] = checked
            if spin_period:
                self.messages[row]["period_ms"] = spin_period.value()
            self.save_messages()
    
    def _start_periodic_timer(self, row: int):
        """Start periodic timer for message at row."""
        if not self.is_connected():
            return
        
        self._stop_periodic_timer(row)
        
        spin_period = self.message_table.cellWidget(row, 5)
        if not spin_period:
            return
        
        period_ms = spin_period.value()
        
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
    
    def _send_periodic_message(self, row: int):
        """Send periodic message from row."""
        if not self.is_connected():
            self._stop_periodic_timer(row)
            return
        
        # Skip if busy
        if self.is_busy():
            logger.debug(f"Skipped periodic message (row {row+1}): busy")
            return
        
        if row >= len(self.messages):
            return
        
        message_hex = self.messages[row]["message"]
        name = self.messages[row]["name"]
        
        try:
            uds_message = uiData_udsMessage.from_hex_string(message_hex)
            self.send_message.emit(uds_message.uds_message, f"Periodic: {name}")
        except ValueError as e:
            logger.error(f"Periodic send failed for '{name}': {e}")
            self.log_message.emit(f"Periodic message '{name}' failed: {e}", "ERROR")
    
    # ==================== Sequential Sending Methods ====================
    
    def on_send_sequence(self):
        """Send all messages marked for sequence."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        
        if self.is_busy():
            self.log_message.emit("Cannot start sequence: send operation in progress or queue not empty", "ERROR")
            return
        
        sequence = []
        for row in range(self.message_table.rowCount()):
            chk_widget = self.message_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked() and row < len(self.messages):
                    sequence.append({
                        'hex': self.messages[row]["message"],
                        'name': self.messages[row]["name"]
                    })
        
        if not sequence:
            self.log_message.emit("No messages selected for sequence", "WARNING")
            return
        
        self.log_message.emit(f"Starting sequence send: {len(sequence)} message(s)", "INFO")
        
        # Queue all messages
        for msg in sequence:
            try:
                uds_message = uiData_udsMessage.from_hex_string(msg['hex'])
                self.send_message.emit(uds_message.uds_message, f"Sequence: {msg['name']}")
            except ValueError as e:
                self.log_message.emit(f"Skipping '{msg['name']}': {e}", "ERROR")
    
    # ==================== Diagnostic Operations ====================
    
    def on_default_session(self):
        """Send Default Session (10 01) command."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        self.send_message.emit(bytes([0x10, 0x01]), "Default Session (10 01)")
    
    def on_extended_session(self):
        """Send Extended Diagnostic Session (10 03) command."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        self.send_message.emit(bytes([0x10, 0x03]), "Extended Session (10 03)")
    
    def on_programming_session(self):
        """Send Programming Session (10 02) command."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        self.send_message.emit(bytes([0x10, 0x02]), "Programming Session (10 02)")
    
    def on_tester_present(self):
        """Send Tester Present (3E 00) command."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        self.send_message.emit(bytes([0x3E, 0x00]), "Tester Present (3E 00)")
    
    def _send_tester_present_auto(self):
        """Internal method to send tester present (called by timer)."""
        if self.is_connected() and not self.is_busy():
            try:
                self.send_message.emit(bytes([0x3E, 0x80]), "Auto Tester Present (3E 80)")
                self.log_message.emit("Auto Tester Present (3E 00) sent", "INFO")
            except Exception as e:
                self.log_message.emit(f"Auto Tester Present failed: {e}", "WARNING")
        else:
            logger.debug("Skipped auto Tester Present (send in progress)")
    
    def on_keep_session_toggled(self, checked: bool):
        """Handle keep session toggle."""
        if checked:
            if not self.is_connected():
                self.log_message.emit("Cannot start keep session: Not connected", "WARNING")
                self.keep_session_checkbox.setChecked(False)
                return
            
            self.keep_session_timer.start()
            self.log_message.emit("Keep session started (3E 00 every 2s)", "INFO")
        else:
            self.keep_session_timer.stop()
            self.log_message.emit("Keep session stopped", "INFO")
    
    def on_security_unlock(self):
        """Handle security unlock button click."""
        if not self.is_connected():
            self.log_message.emit("Cannot unlock security: Not connected", "ERROR")
            return
        
        level_text = self.security_level_combo.currentText()
        level = int(level_text.split()[-1])
        
        self.log_message.emit(f"Starting security access sequence for Level {level:02X}...", "INFO")
        
        seed_request = bytes([0x27, level])
        self.send_message.emit(seed_request, f"Security Seed Request (27 {level:02X})")
        self.log_message.emit("Security key calculation not implemented - seed will be displayed in log", "WARNING")
