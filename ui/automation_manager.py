"""Automation Test Manager for DoIP UDS Tool.

This module manages:
- Automation test sequences
- Expected response validation with pattern matching
- Test execution and result reporting
"""

import os
import json
import re
import time
from collections import deque
from typing import Optional, Callable
from PyQt6.QtWidgets import (
    QTableWidget, QPushButton, QCheckBox, QTableWidgetItem, 
    QDialog, QWidget, QHBoxLayout, QHeaderView
)
from PyQt6.QtCore import Qt, pyqtSignal, QObject

from .ui_data import uiData_udsMessage
from utils.logger import get_logger
from utils.config import (
    COL_WIDTH_SEND_BTN,
    COL_WIDTH_SEQ_CHECK,
    COL_WIDTH_NAME,
    AUTOMATION_FILE,
    DEFAULT_TEST_TIMEOUT_MS
)

logger = get_logger(__name__)

class AutomationRow:
    """Represents one automation test case with expected response pattern."""
    
    def __init__(self, message: str = "", name: str = "", expected: str = ""):
        """Initialize automation row.
        
        Args:
            message: UDS message in hex format (e.g., "22 F1 90")
            name: Descriptive name for the test case
            expected: Expected response pattern (e.g., "62 F1 90 XX [17 bytes]")
        """
        self.message  = message
        self.name     = name
        self.expected = expected
        self.last_result: Optional[str] = None  # "PASS", "FAIL", or error message
        
        # Widgets (created by build_widgets)
        self.send_button  : Optional[QPushButton]      = None
        self.seq_checkbox : Optional[QCheckBox]        = None
        self.message_item : Optional[QTableWidgetItem] = None
        self.name_item    : Optional[QTableWidgetItem] = None
        self.expected_item: Optional[QTableWidgetItem] = None
        self.result_item  : Optional[QTableWidgetItem] = None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "message": self.message,
            "name": self.name,
            "expected": self.expected
        }
    
    @staticmethod
    def from_dict(data: dict) -> 'AutomationRow':
        """Create AutomationRow from dictionary."""
        return AutomationRow(
            message=data.get("message", ""),
            name=data.get("name", ""),
            expected=data.get("expected", "")
        )
    
    def build_widgets(self, row_index: int, table: QTableWidget, manager: 'AutomationManager'):
        """Build and insert all widgets for this row into the table.
        
        Args:
            row_index: Row index in table
            table: QTableWidget to insert widgets into
            manager: AutomationManager instance for callbacks
        """
        # Column 0: Send button
        self.send_button = QPushButton("Test")
        self.send_button.clicked.connect(lambda: manager.on_test_single(row_index))
        table.setCellWidget(row_index, 0, self.send_button)
        
        # Column 1: Sequence checkbox
        self.seq_checkbox = QCheckBox()
        seq_widget = QWidget()
        seq_layout = QHBoxLayout(seq_widget)
        seq_layout.addWidget(self.seq_checkbox)
        seq_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        seq_layout.setContentsMargins(0, 0, 0, 0)
        table.setCellWidget(row_index, 1, seq_widget)
        
        # Column 2: Message (hex) - editable + draggable
        self.message_item = QTableWidgetItem(self.message)
        self.message_item.setFlags(self.message_item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDragEnabled)
        table.setItem(row_index, 2, self.message_item)
        
        # Column 3: Name - editable + draggable (SAME FLAGS to avoid drag issues)
        self.name_item = QTableWidgetItem(self.name)
        self.name_item.setFlags(self.name_item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDragEnabled)
        table.setItem(row_index, 3, self.name_item)
        
        # Column 4: Expected response pattern - editable + draggable (SAME FLAGS)
        self.expected_item = QTableWidgetItem(self.expected)
        self.expected_item.setFlags(self.expected_item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsDragEnabled)
        table.setItem(row_index, 4, self.expected_item)
        
        # Column 5: Result - read-only
        self.result_item = QTableWidgetItem(self.last_result or "")
        self.result_item.setFlags(self.result_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        table.setItem(row_index, 5, self.result_item)


class AutomationManager(QObject):
    """Manager for automation test sequences and validation.
    
    Signals:
        log_message: Emitted when a log message should be displayed
        send_message: Emitted when a UDS message should be sent (bytes, description)
    """
    
    # Signals
    log_message  = pyqtSignal(str, str)    # message, type (INFO/ERROR/WARNING)
    send_message = pyqtSignal(bytes, str)  # uds_bytes, description
    
    def __init__(
        self,
        automation_table     : QTableWidget,
        add_button           : QPushButton,
        edit_button          : QPushButton,
        delete_button        : QPushButton,
        import_button        : QPushButton,
        export_button        : QPushButton,
        run_sequence_button  : QPushButton,
        clear_results_button : QPushButton,
        is_connected_callback: Callable[[], bool],
        is_busy_callback     : Callable[[], bool]
    ):
        """Initialize automation manager.
        
        Args:
            automation_table: QTableWidget for automation test cases
            add_button: Button to add new test case
            edit_button: Button to edit selected test case
            delete_button: Button to delete test case(s)
            import_button: Button to import tests from JSON
            export_button: Button to export tests to JSON
            run_sequence_button: Button to run test sequence
            clear_results_button: Button to clear test results
            is_connected_callback: Function to check if device is connected
            is_busy_callback: Function to check if send operation is busy
        """
        super().__init__()
        
        # UI widgets
        self.automation_table     = automation_table
        self.add_button           = add_button
        self.edit_button          = edit_button
        self.delete_button        = delete_button
        self.import_button        = import_button
        self.export_button        = export_button
        self.run_sequence_button  = run_sequence_button
        self.clear_results_button = clear_results_button
        
        # Callbacks
        self.is_connected = is_connected_callback
        self.is_busy      = is_busy_callback
        
        # Automation test cases storage
        self.automation_rows: list[AutomationRow] = []
        
        # Pending tests queue: (AutomationRow, sent_timestamp, timeout_ms)
        # Using deque for efficient FIFO operations
        self.pending_tests: deque[tuple[AutomationRow, float, int]] = deque()
        
        # Connect signals
        self._connect_signals()
        
        # Setup table columns
        self._setup_automation_table_columns()
    
    def _connect_signals(self):
        """Connect UI signals to slots."""
        self.add_button.clicked.connect(self.on_add_test)
        self.edit_button.clicked.connect(self.on_edit_test)
        self.delete_button.clicked.connect(self.on_delete_test)
        self.import_button.clicked.connect(self.on_import_clicked)
        self.export_button.clicked.connect(self.on_export_clicked)
        self.run_sequence_button.clicked.connect(self.on_run_sequence)
        self.clear_results_button.clicked.connect(self.on_clear_results)
        
        self.automation_table.itemChanged.connect(self.on_item_changed)
        
        # Override dropEvent via subclass for drag-drop support
        class DragDropAutomationTable(QTableWidget):
            def __init__(self, parent, manager):
                super().__init__(parent)
                self.manager = manager
            
            def dropEvent(self, event):
                """Override drop to handle reordering - swap AutomationRow objects."""
                if event.source() == self:
                    # Get source and destination rows
                    source_row = self.currentRow()
                    drop_pos = event.position().toPoint() if hasattr(event.position(), 'toPoint') else event.pos()
                    dest_row = self.indexAt(drop_pos).row()
                    
                    if source_row >= 0 and dest_row >= 0 and source_row != dest_row:
                        # Swap AutomationRow objects (they already have correct data)
                        auto_row = self.manager.automation_rows.pop(source_row)
                        self.manager.automation_rows.insert(dest_row, auto_row)
                        
                        # Rebuild entire table display (handles signal disconnect internally)
                        self.manager._rebuild_table_display()
                        
                        # Select moved row
                        self.selectRow(dest_row)
                        
                        # Save
                        self.manager.save_automation_tests()
                        self.manager.log_message.emit("Test order updated", "INFO")
                    
                    # Always accept to prevent Qt from moving items
                    event.accept()
                    return
                
                # Fallback to default for external drops
                super().dropEvent(event)
        
        # Replace table class (monkey patch)
        original_table = self.automation_table
        new_table = DragDropAutomationTable(original_table.parent(), self)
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
        
        self.automation_table = new_table
        
        # Reconnect signals to new table
        self.automation_table.itemChanged.connect(self.on_item_changed)
    
    def _setup_automation_table_columns(self):
        """Setup automation table column widths and resize modes."""
        header = self.automation_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)  # Test button
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)  # Seq checkbox
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)  # Message
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)  # Name
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)  # Expected
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)  # Result
        header.resizeSection(0, COL_WIDTH_SEND_BTN)
        header.resizeSection(1, COL_WIDTH_SEQ_CHECK)
        header.resizeSection(3, COL_WIDTH_NAME)
        header.resizeSection(5, 100)  # Result column width
        
        # Setup select all/none functionality on column 1 header click
        self._setup_select_all_header()
    
    def _setup_select_all_header(self):
        """Setup header click to toggle all sequence checkboxes."""
        # Track select all state
        self._all_selected = False
        
        # Change column 1 header text to indicate clickable
        self.automation_table.horizontalHeaderItem(1).setText("[-]")  # Initial/unknown state
        self.automation_table.horizontalHeaderItem(1).setToolTip("Click to select/unselect all")
        
        # Connect header click signal
        header = self.automation_table.horizontalHeader()
        header.sectionClicked.connect(self._on_header_clicked)
    
    def _on_header_clicked(self, logical_index):
        """Handle header click - toggle all checkboxes if column 1."""
        if logical_index != 1:  # Only column 1 (sequence)
            return
        
        # Toggle state
        self._all_selected = not self._all_selected
        
        # Update all checkboxes
        for row in range(self.automation_table.rowCount()):
            chk_widget = self.automation_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence:
                    chk_sequence.setChecked(self._all_selected)
        
        # Update header text
        if self._all_selected:
            self.automation_table.horizontalHeaderItem(1).setText("[X]")  # Checked
        else:
            self.automation_table.horizontalHeaderItem(1).setText("[ ]")  # Unchecked
    
    def load_automation_tests(self):
        """Load automation tests from file."""
        if not os.path.exists(AUTOMATION_FILE):
            self._create_default_tests()
            return
        
        try:
            with open(AUTOMATION_FILE, "r", encoding="utf-8") as f:
                tests_data = json.load(f)
            
            self.automation_rows.clear()
            for test_data in tests_data:
                self.automation_rows.append(AutomationRow.from_dict(test_data))
            
            self._rebuild_table_display()
            logger.info(f"Loaded {len(self.automation_rows)} automation test cases")
            
        except Exception as e:
            logger.error(f"Failed to load automation tests: {e}")
            self._create_default_tests()
    
    def save_automation_tests(self):
        """Save automation tests to file."""
        try:
            # Ensure config directory exists
            os.makedirs(os.path.dirname(AUTOMATION_FILE), exist_ok=True)
            
            # Convert to dict for JSON (data already synced via on_item_changed)
            tests_data = [row.to_dict() for row in self.automation_rows]
            
            with open(AUTOMATION_FILE, "w", encoding="utf-8") as f:
                json.dump(tests_data, f, indent=2)
            
            logger.debug(f"Saved {len(self.automation_rows)} automation test cases")
            
        except Exception as e:
            logger.error(f"Failed to save automation tests: {e}")
    
    def _create_default_tests(self):
        """Create default automation test cases."""
        default_data = [
            {
                "name"    : "Read VIN",
                "message" : "22 F1 90",
                "expected": "62 F1 90 [17 bytes]"
            },
            {
                "name"    : "Read ECU Serial",
                "message" : "22 F1 8C",
                "expected": "62 F1 8C XX XX XX XX"
            },
            {
                "name"    : "Tester Present",
                "message" : "3E 00",
                "expected": "7E 00"
            }
        ]
        
        self.automation_rows.clear()
        for test_data in default_data:
            self.automation_rows.append(AutomationRow.from_dict(test_data))
        
        self._rebuild_table_display()
        self.save_automation_tests()
        logger.info("Created default automation test cases")
    
    def _rebuild_table_display(self):
        """Rebuild table display from automation_rows."""
        # Disconnect itemChanged to prevent spam during rebuild
        try:
            self.automation_table.itemChanged.disconnect(self.on_item_changed)
        except:
            pass
        
        # Clear table
        self.automation_table.setRowCount(0)
        
        # Build each row
        for row_index, auto_row in enumerate(self.automation_rows):
            self.automation_table.insertRow(row_index)
            auto_row.build_widgets(row_index, self.automation_table, self)
        
        # Reconnect itemChanged
        self.automation_table.itemChanged.connect(self.on_item_changed)
    
    def on_add_test(self):
        """Handle add test button click."""
        # For now, add empty row - can create dialog later if needed
        new_row = AutomationRow(message="", name="New Test", expected="")
        self.automation_rows.append(new_row)
        
        self._rebuild_table_display()
        self.save_automation_tests()
        self.log_message.emit("Added new test case", "INFO")
    
    def on_edit_test(self):
        """Handle edit test button click."""
        current_row = self.automation_table.currentRow()
        
        if current_row < 0:
            self.log_message.emit("No test case selected", "WARNING")
            return
        
        # For now, just focus on message cell for editing
        self.automation_table.setCurrentCell(current_row, 2)
        self.automation_table.editItem(self.automation_table.item(current_row, 2))
    
    def on_delete_test(self):
        """Handle delete test button click."""
        checked_rows = []
        for row in range(self.automation_table.rowCount()):
            chk_widget = self.automation_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked():
                    checked_rows.append(row)
        
        if not checked_rows:
            current_row = self.automation_table.currentRow()
            if current_row < 0:
                self.log_message.emit("No test case selected", "WARNING")
                return
            checked_rows = [current_row]
        
        # Delete
        checked_rows.sort(reverse=True)
        for row in checked_rows:
            if row < len(self.automation_rows):
                self.automation_rows.pop(row)
        
        self._rebuild_table_display()
        self.save_automation_tests()
        
        if len(checked_rows) == 1:
            self.log_message.emit("Deleted test case", "INFO")
        else:
            self.log_message.emit(f"Deleted {len(checked_rows)} test cases", "INFO")
    
    def on_test_single(self, row):
        """Run single test case (callback from AutomationRow.build_widgets)."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        
        if row >= len(self.automation_rows):
            return
        
        auto_row = self.automation_rows[row]
        
        try:
            uds_message = uiData_udsMessage.from_hex_string(auto_row.message)
            
            # Add to pending queue with timestamp and timeout
            sent_time = time.time()
            timeout_ms = DEFAULT_TEST_TIMEOUT_MS
            self.pending_tests.append((auto_row, sent_time, timeout_ms))
            
            # Send message
            self.send_message.emit(uds_message.uds_message, f"Test: {auto_row.name}")
            self.log_message.emit(f"Running test: {auto_row.name}", "INFO")
            
        except ValueError as e:
            self.log_message.emit(f"Invalid hex in test '{auto_row.name}': {e}", "ERROR")
    
    def on_run_sequence(self):
        """Run all test cases marked for sequence."""
        if not self.is_connected():
            self.log_message.emit("Not connected to device", "ERROR")
            return
        
        if self.is_busy():
            self.log_message.emit("Cannot start test sequence: send operation in progress", "ERROR")
            return
        
        sequence = []
        for row in range(self.automation_table.rowCount()):
            chk_widget = self.automation_table.cellWidget(row, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence and chk_sequence.isChecked() and row < len(self.automation_rows):
                    sequence.append(self.automation_rows[row])
        
        if not sequence:
            self.log_message.emit("No test cases selected for sequence", "WARNING")
            return
        
        self.log_message.emit(f"Starting test sequence: {len(sequence)} test(s)", "INFO")
        
        # Queue all tests with metadata
        sent_time = time.time()
        timeout_ms = DEFAULT_TEST_TIMEOUT_MS
        
        for auto_row in sequence:
            try:
                uds_message = uiData_udsMessage.from_hex_string(auto_row.message)
                
                # Add to pending queue with timestamp
                self.pending_tests.append((auto_row, sent_time, timeout_ms))
                sent_time += 0.001  # Slight offset to maintain order
                
                # Queue message for sending
                self.send_message.emit(uds_message.uds_message, f"Test: {auto_row.name}")
            except ValueError as e:
                self.log_message.emit(f"Skipping '{auto_row.name}': {e}", "ERROR")
    
    def on_clear_results(self):
        """Clear all test results."""
        for row_index, auto_row in enumerate(self.automation_rows):
            auto_row.last_result = None
            result_item = self.automation_table.item(row_index, 5)
            if result_item:
                result_item.setText("")
                result_item.setBackground(Qt.GlobalColor.white)
            
            # Uncheck sequence checkbox
            chk_widget = self.automation_table.cellWidget(row_index, 1)
            if chk_widget:
                chk_sequence = chk_widget.findChild(QCheckBox)
                if chk_sequence:
                    chk_sequence.setChecked(False)
        
        # Reset header checkbox state
        self._all_selected = False
        self.automation_table.horizontalHeaderItem(1).setText("[-]")
        
        self.log_message.emit("Cleared all test results", "INFO")
    
    def clear_pending_tests(self):
        """Clear all pending tests from queue.
        
        Call this when:
        - User disconnects from device
        - User wants to stop sequence
        - Need to reset test state
        """
        if self.pending_tests:
            count = len(self.pending_tests)
            self.pending_tests.clear()
            self.log_message.emit(f"Cleared {count} pending test(s) from queue", "INFO")
            logger.info(f"Cleared {count} pending tests")
    
    def on_import_clicked(self):
        """Handle import button click - open file dialog."""
        from PyQt6.QtWidgets import QFileDialog
        
        file_path, _ = QFileDialog.getOpenFileName(
            None,
            "Import Automation Tests",
            "",
            "JSON Files (*.json);;All Files (*.*)"
        )
        
        if file_path:
            self.import_from_json(file_path)
    
    def on_export_clicked(self):
        """Handle export button click - open file dialog."""
        from PyQt6.QtWidgets import QFileDialog
        
        file_path, _ = QFileDialog.getSaveFileName(
            None,
            "Export Automation Tests",
            "automation_tests.json",
            "JSON Files (*.json);;All Files (*.*)"
        )
        
        if file_path:
            self.export_to_json(file_path)
    
    def export_to_json(self, file_path: str):
        """Export automation tests to JSON file.
        
        Args:
            file_path: Path to export file
        """
        try:
            tests_data = [row.to_dict() for row in self.automation_rows]
            
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(tests_data, f, indent=2)
            
            self.log_message.emit(f"Exported {len(tests_data)} tests to {file_path}", "INFO")
            logger.info(f"Exported automation tests to {file_path}")
            
        except Exception as e:
            self.log_message.emit(f"Export failed: {e}", "ERROR")
            logger.error(f"Failed to export automation tests: {e}")
    
    def import_from_json(self, file_path: str):
        """Import automation tests from JSON file.
        
        Args:
            file_path: Path to import file
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                tests_data = json.load(f)
            
            # Validate data format
            if not isinstance(tests_data, list):
                raise ValueError("JSON file must contain a list of test cases")
            
            # Convert to AutomationRow objects
            self.automation_rows.clear()
            for test_data in tests_data:
                self.automation_rows.append(AutomationRow.from_dict(test_data))
            
            # Rebuild table
            self._rebuild_table_display()
            
            # Save to default location
            self.save_automation_tests()
            
            self.log_message.emit(f"Imported {len(tests_data)} tests from {file_path}", "INFO")
            logger.info(f"Imported automation tests from {file_path}")
            
        except json.JSONDecodeError as e:
            self.log_message.emit(f"Invalid JSON format: {e}", "ERROR")
            logger.error(f"Failed to parse JSON: {e}")
        except Exception as e:
            self.log_message.emit(f"Import failed: {e}", "ERROR")
            logger.error(f"Failed to import automation tests: {e}")
    
    def on_item_changed(self, item: QTableWidgetItem):
        """Handle cell edit - sync to AutomationRow."""
        if not item:
            return
        
        row = item.row()
        col = item.column()
        
        if col not in [2, 3, 4] or row >= len(self.automation_rows):
            return
        
        new_value = item.text().strip()
        auto_row = self.automation_rows[row]
        
        if col == 2:  # Message column
            try:
                hex_str = new_value.replace('0x', '').replace('0X', '')
                hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ').replace(' ', '')
                if hex_str and len(hex_str) % 2 == 0:
                    bytes.fromhex(hex_str)
                    auto_row.message = new_value
                    self.save_automation_tests()
                    self.log_message.emit(f"Updated message: {new_value}", "INFO")
                else:
                    item.setText(auto_row.message)
            except ValueError:
                item.setText(auto_row.message)
        
        elif col == 3:  # Name column
            if new_value:
                auto_row.name = new_value
                self.save_automation_tests()
                self.log_message.emit(f"Updated name: {new_value}", "INFO")
            else:
                item.setText(auto_row.name)  # Restore old value (drag-drop protection)
        
        elif col == 4:  # Expected pattern column - SAME protection as other columns
            # Allow empty expected (some tests may not need validation)
            # But restore old value if drag-drop cleared it unintentionally
            if new_value or not auto_row.expected:
                auto_row.expected = new_value
                self.save_automation_tests()
                if new_value:
                    self.log_message.emit(f"Updated expected: {new_value}", "INFO")
            else:
                item.setText(auto_row.expected)  # Restore old value (drag-drop protection)
    
    def validate_response(self, response_bytes: bytes, auto_row: AutomationRow) -> tuple[bool, str]:
        """Validate response against expected pattern.
        
        Args:
            response_bytes: Actual response bytes from ECU
            auto_row: AutomationRow with expected pattern
        
        Returns:
            (is_valid, message) - True if valid, False otherwise with reason
        
        Pattern syntax:
            - Exact bytes: "62 F1 90 01 02 03"
            - Wildcard byte: "XX" matches any single byte
            - Multiple bytes: "[n bytes]" matches n bytes of any value
            - Combined: "62 F1 90 XX [17 bytes] 00"
        """
        try:
            pattern = auto_row.expected.strip()
            
            if not pattern:
                return True, "No expected pattern specified"
            
            # Convert response to hex string for comparison
            response_hex = " ".join(f"{b:02X}" for b in response_bytes)
            
            # Parse pattern
            pattern_parts = []
            tokens        = pattern.upper().split()
            
            i = 0
            while i < len(tokens):
                token = tokens[i]
                
                # Check for [n bytes] pattern
                if token == "[" and i + 2 < len(tokens) and tokens[i + 2] == "]":
                    try:
                        n_bytes = int(tokens[i + 1])
                        pattern_parts.append(("multi_wildcard", n_bytes))
                        i += 3
                        continue
                    except ValueError:
                        pass
                
                # Check for [n
                if token.startswith("[") and "BYTES" in token.upper():
                    match = re.match(r'\[(\d+)\s*BYTES?\]', token.upper())
                    if match:
                        n_bytes = int(match.group(1))
                        pattern_parts.append(("multi_wildcard", n_bytes))
                        i += 1
                        continue
                
                # Wildcard
                if token == "XX":
                    pattern_parts.append(("wildcard", None))
                    i += 1
                    continue
                
                # Exact hex byte
                try:
                    byte_val = int(token, 16)
                    pattern_parts.append(("exact", byte_val))
                    i += 1
                except ValueError:
                    return False, f"Invalid pattern token: {token}"
            
            # Validate response against pattern
            response_idx = 0
            pattern_idx  = 0
            
            while pattern_idx < len(pattern_parts):
                part_type, part_value = pattern_parts[pattern_idx]
                
                if response_idx >= len(response_bytes):
                    return False, f"Response too short (expected more bytes at position {response_idx})"
                
                if part_type == "exact":
                    if response_bytes[response_idx] != part_value:
                        return False, f"Mismatch at byte {response_idx}: expected {part_value:02X}, got {response_bytes[response_idx]:02X}"
                    response_idx += 1
                
                elif part_type == "wildcard":
                    response_idx += 1
                
                elif part_type == "multi_wildcard":
                    if response_idx + part_value > len(response_bytes):
                        return False, f"Response too short for [{part_value} bytes] at position {response_idx}"
                    response_idx += part_value
                
                pattern_idx += 1
            
            # Check if response has extra bytes
            if response_idx < len(response_bytes):
                return False, f"Response has extra bytes: expected {response_idx}, got {len(response_bytes)}"
            
            return True, "PASS"
            
        except Exception as e:
            logger.error(f"Error validating response: {e}")
            return False, f"Validation error: {e}"
    
    def on_response_received(self, response_bytes: bytes):
        """Called when response is received - validate against pending test.
        
        Args:
            response_bytes: Response bytes from ECU
        """
        if not self.pending_tests:
            logger.debug("No pending test for response validation")
            return
        
        # Pop next test from queue (FIFO)
        auto_row, sent_time, timeout_ms = self.pending_tests.popleft()
        
        # Check timeout
        elapsed_ms = (time.time() - sent_time) * 1000
        if elapsed_ms > timeout_ms:
            self.log_message.emit(
                f"Test '{auto_row.name}' timeout ({elapsed_ms:.0f}ms > {timeout_ms}ms), skipping validation",
                "WARNING"
            )
            logger.warning(f"Test timeout: {auto_row.name}, elapsed={elapsed_ms:.0f}ms")
            
            # Update result as timeout
            auto_row.last_result = f"TIMEOUT ({elapsed_ms:.0f}ms)"
            
            try:
                row_index = self.automation_rows.index(auto_row)
                result_item = self.automation_table.item(row_index, 5)
                
                if result_item:
                    result_item.setText(auto_row.last_result)
                    result_item.setBackground(Qt.GlobalColor.yellow)  # Yellow for timeout
            except ValueError:
                logger.error("AutomationRow not found in automation_rows list")
            
            return
        
        # Validate response
        is_valid, message = self.validate_response(response_bytes, auto_row)
        
        # Update result
        auto_row.last_result = message
        
        # Find row index to update result item in table
        try:
            row_index = self.automation_rows.index(auto_row)
            result_item = self.automation_table.item(row_index, 5)  # Column 5 = Result
            
            if result_item:
                result_item.setText(message)
                
                # Color code result
                if is_valid:
                    result_item.setBackground(Qt.GlobalColor.green)
                else:
                    result_item.setBackground(Qt.GlobalColor.red)
            else:
                logger.warning(f"Result item not found for row {row_index}")
                
        except ValueError:
            logger.error("AutomationRow not found in automation_rows list")
        
        # Log result with elapsed time
        elapsed_ms = (time.time() - sent_time) * 1000
        result_type = "INFO" if is_valid else "ERROR"
        self.log_message.emit(f"Test '{auto_row.name}': {message} ({elapsed_ms:.0f}ms)", result_type)
