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


class MessageRow:
    """Represents one row in the message table with all its widgets and data."""
    
    def __init__(self, message: str = "", name: str = "", periodic: bool = False, period_ms: int = 1000):
        """Initialize message row.
        
        Args:
            message: UDS message in hex format (e.g., "22 F1 90")
            name: Descriptive name for the message
            periodic: Whether periodic sending is enabled
            period_ms: Period in milliseconds for periodic sending
        """
        self.message   = message
        self.name      = name
        self.periodic  = periodic
        self.period_ms = period_ms
        
        # Widgets (created by build_widgets)
        self.send_button      : Optional[QPushButton]      = None
        self.seq_checkbox     : Optional[QCheckBox]        = None
        self.message_item     : Optional[QTableWidgetItem] = None
        self.name_item        : Optional[QTableWidgetItem] = None
        self.periodic_checkbox: Optional[QCheckBox]        = None
        self.period_spinbox   : Optional[QSpinBox]         = None
        self.timer            : Optional[QTimer]           = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "message": self.message,
            "name": self.name,
            "periodic": self.periodic,
            "period_ms": self.period_ms
        }
    
    @staticmethod
    def from_dict(data: dict) -> 'MessageRow':
        """Create MessageRow from dictionary."""
        return MessageRow(
            message   = data.get("message", ""),
            name      = data.get("name", ""),
            periodic  = data.get("periodic", False),
            period_ms = data.get("period_ms", 1000)
        )
    
    def build_widgets(self, row_index: int, table: QTableWidget, manager: 'MessageManager'):
        """Build and insert all widgets for this row into the table.
        
        Args:
            row_index: Row index in table
            table: QTableWidget to insert widgets into
            manager: MessageManager instance for callbacks
        """
        # Column 0: Send button
        self.send_button = QPushButton("->")
        self.send_button.clicked.connect(lambda: manager.on_send_single_message(row_index))
        table.setCellWidget(row_index, 0, self.send_button)
        
        # Column 1: Sequence checkbox
        self.seq_checkbox = QCheckBox()
        seq_widget        = QWidget()
        seq_layout        = QHBoxLayout(seq_widget)
        seq_layout.addWidget(self.seq_checkbox)
        seq_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        seq_layout.setContentsMargins(0, 0, 0, 0)
        table.setCellWidget(row_index, 1, seq_widget)
        
        # Column 2: Message (hex) - editable item
        self.message_item = QTableWidgetItem(self.message)
        self.message_item.setFlags(self.message_item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDragEnabled)
        table.setItem(row_index, 2, self.message_item)
        
        # Column 3: Name - editable item (SAME FLAGS as message to avoid drag issues)
        self.name_item = QTableWidgetItem(self.name)
        self.name_item.setFlags(self.name_item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDragEnabled)
        table.setItem(row_index, 3, self.name_item)
        
        # Column 4: Periodic checkbox
        self.periodic_checkbox = QCheckBox()
        self.periodic_checkbox.setChecked(self.periodic)
        self.periodic_checkbox.stateChanged.connect(lambda state: manager.on_periodic_changed(row_index, state))
        periodic_widget = QWidget()
        periodic_layout = QHBoxLayout(periodic_widget)
        periodic_layout.addWidget(self.periodic_checkbox)
        periodic_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        periodic_layout.setContentsMargins(0, 0, 0, 0)
        table.setCellWidget(row_index, 4, periodic_widget)
        
        # Column 5: Period spinbox
        self.period_spinbox = QSpinBox()
        self.period_spinbox.setRange(100, 10000)
        self.period_spinbox.setSingleStep(100)
        self.period_spinbox.setValue(self.period_ms)
        self.period_spinbox.valueChanged.connect(lambda value: manager.on_period_changed(row_index, value))
        table.setCellWidget(row_index, 5, self.period_spinbox)
    
    def update_from_widgets(self):
        """Update data from widget values - safe against deleted widgets."""
        try:
            if self.message_item:
                self.message = self.message_item.text()
        except RuntimeError:
            pass  # Widget was deleted
        
        try:
            if self.name_item:
                self.name = self.name_item.text()
        except RuntimeError:
            pass  # Widget was deleted
        
        try:
            if self.periodic_checkbox:
                self.periodic = self.periodic_checkbox.isChecked()
        except RuntimeError:
            pass  # Widget was deleted
        
        try:
            if self.period_spinbox:
                self.period_ms = self.period_spinbox.value()
        except RuntimeError:
            pass  # Widget was deleted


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
        
        # Message library storage - list of MessageRow objects
        self.message_rows: list[MessageRow] = []
        
        # Periodic message timers are now stored in MessageRow objects
        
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
        self.message_table.itemChanged.connect(self.on_message_item_changed)
        
        # Override dropEvent via subclass
        from PyQt6.QtWidgets import QTableWidget
        from PyQt6.QtCore import Qt as QtCore_Qt
        
        class DragDropTableWidget(QTableWidget):
            def __init__(self, parent, manager):
                super().__init__(parent)
                self.manager = manager
            
            def dropEvent(self, event):
                """Override drop to handle reordering - swap MessageRow objects."""
                if event.source() == self:
                    # Get source and destination rows
                    source_row = self.currentRow()
                    drop_pos = event.position().toPoint() if hasattr(event.position(), 'toPoint') else event.pos()
                    dest_row = self.indexAt(drop_pos).row()
                    
                    if source_row >= 0 and dest_row >= 0 and source_row != dest_row:
                        # Swap MessageRow objects (they already have correct data)
                        msg_row = self.manager.message_rows.pop(source_row)
                        self.manager.message_rows.insert(dest_row, msg_row)
                        
                        # Rebuild entire table display (handles signal disconnect internally)
                        self.manager._rebuild_table_display()
                        
                        # Select moved row
                        self.selectRow(dest_row)
                        
                        # Save
                        self.manager.save_messages()
                        self.manager.log_message.emit("Message order updated", "INFO")
                    
                    # Always accept to prevent Qt from moving items
                    event.accept()
                    return
                
                # Fallback to default for external drops
                super().dropEvent(event)
        
        # Replace table class (monkey patch)
        original_table = self.message_table
        new_table = DragDropTableWidget(original_table.parent(), self)
        new_table.setObjectName(original_table.objectName())
        
        # Copy all properties
        new_table.setGeometry(original_table.geometry())
        new_table.setColumnCount(original_table.columnCount())
        new_table.setHorizontalHeaderLabels([original_table.horizontalHeaderItem(i).text() for i in range(original_table.columnCount())])
        new_table.setEditTriggers(original_table.editTriggers())
        new_table.setSelectionMode(original_table.selectionMode())
        new_table.setSelectionBehavior(original_table.selectionBehavior())
        new_table.setDragDropMode(original_table.dragDropMode())
        new_table.setDefaultDropAction(original_table.defaultDropAction())
        
        # Replace in layout
        layout = original_table.parent().layout()
        if layout:
            layout.replaceWidget(original_table, new_table)
        
        original_table.setParent(None)
        original_table.deleteLater()
        
        self.message_table = new_table
        
        # Reconnect signals to new table
        self.message_table.itemChanged.connect(self.on_message_item_changed)
    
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
        
        # Setup select all/none functionality on column 1 header click
        self._setup_select_all_header()
    
    def _setup_select_all_header(self):
        """Setup header click to toggle all sequence checkboxes."""
        # Track select all state
        self._all_selected = False
        
        # Change column 1 header text to indicate clickable
        self.message_table.horizontalHeaderItem(1).setText("[-]")  # Initial/unknown state
        self.message_table.horizontalHeaderItem(1).setToolTip("Click to select/unselect all")
        
        # Connect header click signal
        header = self.message_table.horizontalHeader()
        header.sectionClicked.connect(self._on_header_clicked)
    
    def _on_header_clicked(self, logical_index):
        """Handle header click - toggle all checkboxes if column 1."""
        if logical_index != 1:  # Only column 1 (sequence)
            return
        
        # Toggle state
        self._all_selected = not self._all_selected
        
        # Update all checkboxes
        for row in range(self.message_table.rowCount()):
            chk_widget = self.message_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence:
                    chk_sequence.setChecked(self._all_selected)
        
        # Update header text
        if self._all_selected:
            self.message_table.horizontalHeaderItem(1).setText("[X]")  # Checked
        else:
            self.message_table.horizontalHeaderItem(1).setText("[ ]")  # Unchecked
    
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
        for msg_row in self.message_rows:
            if msg_row.timer:
                msg_row.timer.stop()
                msg_row.timer.deleteLater()
                msg_row.timer = None
        logger.debug("Stopped all periodic timers")
    
    # ==================== Message Library Methods ====================
    
    def load_messages(self):
        """Load message templates from file."""
        if not os.path.exists(MESSAGE_FILE):
            self._create_default_messages()
            return
        
        try:
            with open(MESSAGE_FILE, "r", encoding="utf-8") as f:
                messages_data = json.load(f)
            
            # Convert to MessageRow objects
            self.message_rows.clear()
            for msg_data in messages_data:
                self.message_rows.append(MessageRow.from_dict(msg_data))
            
            # Rebuild table display
            self._rebuild_table_display()
            logger.info(f"Loaded {len(self.message_rows)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to load messages: {e}")
            self._create_default_messages()
    
    def save_messages(self):
        """Save message templates to file."""
        try:
            # Convert to dict for JSON (data already synced via on_message_item_changed)
            messages_data = [msg_row.to_dict() for msg_row in self.message_rows]
            
            with open(MESSAGE_FILE, "w", encoding="utf-8") as f:
                json.dump(messages_data, f, indent=2)
            
            logger.debug(f"Saved {len(self.message_rows)} message templates")
            
        except Exception as e:
            logger.error(f"Failed to save messages: {e}")
    
    def _create_default_messages(self):
        """Create default message templates."""
        default_data = [
            {
                "name"       : "Read VIN",
                "message"    : "22 F1 90",
                "periodic"   : False,
                "period_ms"  : 1000
            },
            {
                "name"       : "Read ECU Serial Number",
                "message"    : "22 F1 8C",
                "periodic"   : False,
                "period_ms"  : 1000
            },
            {
                "name"       : "Read ECU Software Version",
                "message"    : "22 F1 95",
                "periodic"   : False,
                "period_ms"  : 1000
            },
            {
                "name"       : "Tester Present",
                "message"    : "3E 00",
                "periodic"   : False,
                "period_ms"  : 2000
            },
            {
                "name"       : "Read DTCs",
                "message"    : "19 02 AF",
                "periodic"   : False,
                "period_ms"  : 1000
            },
        ]
        
        # Convert to MessageRow objects
        self.message_rows.clear()
        for msg_data in default_data:
            self.message_rows.append(MessageRow.from_dict(msg_data))
        
        # Rebuild table and save
        self._rebuild_table_display()
        self.save_messages()
        logger.info("Created default message templates")
    
    def _rebuild_table_display(self):
        """Rebuild table display from message_rows - used after drag-drop."""
        # Disconnect itemChanged to prevent spam during rebuild
        try:
            self.message_table.itemChanged.disconnect(self.on_message_item_changed)
        except:
            pass
        
        # Clear table
        self.message_table.setRowCount(0)
        
        # Build each row from MessageRow objects
        for row_index, msg_row in enumerate(self.message_rows):
            self.message_table.insertRow(row_index)
            msg_row.build_widgets(row_index, self.message_table, self)
        
        self._resize_message_table_columns()
        
        # Reconnect itemChanged
        self.message_table.itemChanged.connect(self.on_message_item_changed)
    
    def _resize_message_table_columns(self):
        """Resize message table columns."""
        self.message_table.horizontalHeader().setStretchLastSection(False)
    
    def on_add_message(self):
        """Handle add message button click."""
        dialog = MessageDialog()
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            new_row = MessageRow.from_dict(data)
            self.message_rows.append(new_row)
            
            # Rebuild table display
            self._rebuild_table_display()
            
            self.save_messages()
            self.log_message.emit(f"Added message: {data['name']}", "INFO")
    
    def on_edit_message(self):
        """Handle edit message button click."""
        current_row = self.message_table.currentRow()
        
        if current_row < 0:
            self.log_message.emit("No message selected", "WARNING")
            return
        
        if current_row >= len(self.message_rows):
            self.log_message.emit("Invalid message index", "ERROR")
            return
        
        current_data = self.message_rows[current_row].to_dict()
        dialog = MessageDialog(message_data=current_data)
        
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.get_data()
            self.message_rows[current_row] = MessageRow.from_dict(data)
            
            # Rebuild table display
            self._rebuild_table_display()
            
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
            if row < len(self.message_rows):
                message_names.append(self.message_rows[row].name or "Unnamed")
        
        # Delete
        checked_rows.sort(reverse=True)
        for row in checked_rows:
            # Stop timer if exists
            if row < len(self.message_rows) and self.message_rows[row].timer:
                self.message_rows[row].timer.stop()
                self.message_rows[row].timer.deleteLater()
                self.message_rows[row].timer = None
            if row < len(self.message_rows):
                self.message_rows.pop(row)
        
        # Rebuild table display
        self._rebuild_table_display()
        
        self.save_messages()
        if len(checked_rows) == 1:
            self.log_message.emit(f"Deleted message: {message_names[0]}", "INFO")
        else:
            self.log_message.emit(f"Deleted {len(checked_rows)} messages", "INFO")
    
    def on_send_single_message(self, row):
        """Send single message from row (callback from MessageRow.build_widgets)."""
        self._send_message_from_row(row)
    
    def on_periodic_changed(self, row, state):
        """Handle periodic checkbox state change (callback from MessageRow.build_widgets)."""
        if row >= len(self.message_rows):
            return
        
        msg_row = self.message_rows[row]
        checked = (state == 2)  # Qt.CheckState.Checked == 2
        msg_row.periodic = checked
        
        if checked:
            # Start periodic timer
            if not msg_row.timer:
                msg_row.timer = QTimer()
                msg_row.timer.timeout.connect(lambda: self._send_message_from_row(row))
            msg_row.timer.setInterval(msg_row.period_ms)
            msg_row.timer.start()
            logger.info(f"Started periodic send for '{msg_row.name}' every {msg_row.period_ms}ms")
        else:
            # Stop periodic timer
            if msg_row.timer:
                msg_row.timer.stop()
            logger.info(f"Stopped periodic send for '{msg_row.name}'")
        
        self.save_messages()
    
    def on_period_changed(self, row, value):
        """Handle period spinbox value change (callback from MessageRow.build_widgets)."""
        if row >= len(self.message_rows):
            return
        
        msg_row = self.message_rows[row]
        msg_row.period_ms = value
        
        # Update timer interval if running
        if msg_row.timer and msg_row.timer.isActive():
            msg_row.timer.setInterval(value)
        
        self.save_messages()
    
    def _send_message_from_row(self, row):
        """Send UDS message from a table row."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        
        if row >= len(self.message_rows):
            return
        
        msg_row = self.message_rows[row]
        
        try:
            uds_message = uiData_udsMessage.from_hex_string(msg_row.message)
            self.send_message.emit(uds_message.uds_message, f"'{msg_row.name}'")
            
        except ValueError as e:
            self.log_message.emit(f"Invalid hex in '{msg_row.name}': {e}", "ERROR")
    
    def on_message_item_changed(self, item: QTableWidgetItem):
        """Handle message or name edit - sync to MessageRow."""
        if not item:
            return
        
        row = item.row()
        col = item.column()
        
        if col not in [2, 3] or row >= len(self.message_rows):
            return
        
        new_value = item.text().strip()
        msg_row = self.message_rows[row]
        
        if col == 2:  # Message column
            try:
                hex_str = new_value.replace('0x', '').replace('0X', '')
                hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ').replace(' ', '')
                if hex_str and len(hex_str) % 2 == 0:
                    bytes.fromhex(hex_str)
                    msg_row.message = new_value
                    self.save_messages()
                    self.log_message.emit(f"Updated message: {new_value}", "INFO")
                else:
                    # Restore old value silently (may be from drag-drop)
                    item.setText(msg_row.message)
            except ValueError:
                # Restore old value silently (may be from drag-drop)
                item.setText(msg_row.message)
        
        elif col == 3:  # Name column - SAME protection as message column
            if new_value:  # Only update if not empty
                msg_row.name = new_value
                self.save_messages()
                self.log_message.emit(f"Updated name: {new_value}", "INFO")
            else:  # Restore old value silently (may be from drag-drop)
                item.setText(msg_row.name)
    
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
                if chk_sequence and chk_sequence.isChecked() and row < len(self.message_rows):
                    msg_row = self.message_rows[row]
                    sequence.append({
                        'hex': msg_row.message,
                        'name': msg_row.name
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
        
        if self.is_busy():
            self.log_message.emit("Cannot start security unlock: send operation in progress", "ERROR")
            return
        
        # Get security level from combo box
        level_text = self.security_level_combo.currentText()
        try:
            # Parse level from text like "Level 01" or "01"
            parts = level_text.split()
            level = int(parts[-1], 16) if parts[-1].startswith('0x') else int(parts[-1], 16)
        except (ValueError, IndexError):
            self.log_message.emit(f"Invalid security level format: {level_text}", "ERROR")
            return
        
        # Delegate to security manager (via signal)
        self.log_message.emit(f"security_unlock_requested:{level:02X}", "INTERNAL")
