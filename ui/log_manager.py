"""Log manager for DoIP diagnostic tool.

This module provides centralized log window management with filtering,
auto-scrolling, and file saving capabilities.
"""

import os
from datetime import datetime
from typing import Optional, Dict
from PyQt6.QtWidgets import QTextEdit, QCheckBox, QLineEdit
from PyQt6.QtGui import QTextCursor

from utils.logger import get_logger
from utils.config import DATA_DIR

logger = get_logger(__name__)
LOG_DIR = os.path.join(os.path.dirname(DATA_DIR), ".log")


class LogManager:
    """Manages log window display, filtering, and file saving.
    
    This class handles all log-related operations:
    - Color-coded message logging (INFO, SEND, RECV, ERROR, WARNING)
    - Log level filtering with checkboxes
    - Auto-scroll control
    - Auto-save to file
    - Circular buffer to prevent memory issues
    
    Attributes:
        text_edit: QTextEdit widget for displaying logs
        log_filters: Dict of log level enabled states
        all_log_entries: List of (msg_type, html_string) tuples
        max_log_entries: Maximum number of log entries to keep
    """
    
    def __init__(self, text_edit: QTextEdit, 
                 filter_checkboxes   : Dict[str, QCheckBox],
                 auto_scroll_checkbox: QCheckBox,
                 auto_save_checkbox  : QCheckBox,
                 log_path_line_edit  : QLineEdit) -> None  : 
        """Initialize log manager.
        
        Args:
            text_edit: QTextEdit widget for log display
            filter_checkboxes: Dict mapping log level to filter checkbox
            auto_scroll_checkbox: Checkbox for auto-scroll control
            auto_save_checkbox: Checkbox for auto-save control
            log_path_line_edit: LineEdit showing log file path
        """
        self.text_edit            = text_edit
        self.filter_checkboxes    = filter_checkboxes
        self.auto_scroll_checkbox = auto_scroll_checkbox
        self.auto_save_checkbox   = auto_save_checkbox
        self.log_path_line_edit   = log_path_line_edit
        
        # Log level filters (all enabled by default)
        self.log_filters = {
            "INFO"   : True,
            "SEND"   : True,
            "RECV"   : True,
            "ERROR"  : True,
            "WARNING": True
        }
        
        # Store all log entries for filtering (pre-formatted HTML for performance)
        self.all_log_entries = []  # List of (msg_type, html_string) tuples
        self.max_log_entries = 10000  # Limit to prevent memory issues
        
        # Log file settings
        self.log_file_path: Optional[str] = None
        self.log_file_handle: Optional[object] = None
        
        # Color map for message types
        self.color_map = {
            "INFO"   : "#808080",   # Gray
            "SEND"   : "#2196F3",   # Blue
            "RECV"   : "#4CAF50",   # Green
            "ERROR"  : "#f44336",   # Red
            "WARNING": "#FF9800"    # Orange
        }
        
        # Connect filter checkbox signals
        for level, checkbox in self.filter_checkboxes.items():
            checkbox.toggled.connect(lambda checked, lvl=level: self._on_log_filter_toggled(lvl, checked))
        
        # Ensure log directory exists
        self._ensure_log_directory()
        
        # Initialize log file path with timestamp
        self._init_log_file_path()
    
    def _on_log_filter_toggled(self, level: str, checked: bool) -> None:
        """Handle log filter checkbox toggle.
        
        Args:
            level: Log level that was toggled
            checked: New checked state
        """
        self.log_filters[level] = checked
        logger.debug(f"Log filter {level}: {'enabled' if checked else 'disabled'}")
        # Rebuild log display with new filter
        self._rebuild_log_display()
    
    def _rebuild_log_display(self) -> None:
        """Rebuild log display based on current filters."""
        # Disable updates during rebuild to prevent flickering
        self.text_edit.setUpdatesEnabled(False)
        
        # Build filtered HTML in one go (much faster than individual insertions)
        filtered_html = []
        for msg_type, html_entry in self.all_log_entries:
            if self.log_filters.get(msg_type, True):
                filtered_html.append(html_entry)
        
        # Set all HTML at once
        self.text_edit.setHtml(''.join(filtered_html))
        
        # Re-enable updates
        self.text_edit.setUpdatesEnabled(True)
        
        # Scroll to bottom if auto scroll is enabled
        if self.auto_scroll_checkbox.isChecked():
            cursor = self.text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self.text_edit.setTextCursor(cursor)
    
    def log_message(self, message: str, msg_type: str = "INFO") -> None:
        """Add message to log window.
        
        Args:
            message: Message to log
            msg_type: Message type (INFO, SEND, RECV, ERROR, WARNING)
        """
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        
        color = self.color_map.get(msg_type, "#000000")
        formatted_message = f'<span style="color: {color};">[{timestamp}] [{msg_type}] {message}</span><br>'
        
        # Store log entry (pre-formatted HTML for fast filtering)
        self.all_log_entries.append((msg_type, formatted_message))
        
        # Limit log entries to prevent memory issues (circular buffer)
        if len(self.all_log_entries) > self.max_log_entries:
            self.all_log_entries.pop(0)
            # If we hit the limit, rebuild display to remove old entries
            if len(self.all_log_entries) == self.max_log_entries:
                self._rebuild_log_display()
                return  # Already displayed via rebuild
        
        # Check if this log level should be displayed
        if self.log_filters.get(msg_type, True):
            # Check auto-scroll setting
            auto_scroll = self.auto_scroll_checkbox.isChecked()
            
            # Insert at end without scrolling
            if auto_scroll:
                # Move cursor to end and insert (will auto-scroll)
                cursor = self.text_edit.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.text_edit.setTextCursor(cursor)
                self.text_edit.insertHtml(formatted_message)
            else:
                # Save current scroll position
                scrollbar = self.text_edit.verticalScrollBar()
                old_value = scrollbar.value()
                
                # Insert at end
                cursor = self.text_edit.textCursor()
                cursor.movePosition(QTextCursor.MoveOperation.End)
                self.text_edit.setTextCursor(cursor)
                self.text_edit.insertHtml(formatted_message)
                
                # Restore scroll position
                scrollbar.setValue(old_value)
        
        # Write to file if auto-save is enabled
        if self.auto_save_checkbox.isChecked() and self.log_file_handle:
            try:
                plain_message = f"[{timestamp}] [{msg_type}] {message}\n"
                self.log_file_handle.write(plain_message)
                self.log_file_handle.flush()  # Ensure immediate write
            except Exception as e:
                logger.error(f"Failed to write to log file: {e}")
    
    def log_received_message(self, data: bytes) -> None:
        """Log received UDS message.
        
        Args:
            data: Received data as bytes
        """
        hex_str = ' '.join(f'{b:02X}' for b in data)
        self.log_message(f"RX: {hex_str}", "RECV")
    
    def log_error(self, error: str) -> None:
        """Log error message.
        
        Args:
            error: Error message
        """
        self.log_message(error, "ERROR")
    
    def log_warning(self, warning: str) -> None:
        """Log warning message.
        
        Args:
            warning: Warning message
        """
        self.log_message(warning, "WARNING")
    
    def clear_log(self) -> None:
        """Clear all log entries."""
        self.text_edit.clear()
        self.all_log_entries.clear()
        self.log_message("Log cleared.", "INFO")
    
    def get_log_text(self) -> str:
        """Get plain text of all log entries.
        
        Returns:
            Plain text log content
        """
        return self.text_edit.toPlainText()
    
    # ==================== Log File Management ====================
    
    def _ensure_log_directory(self) -> None:
        """Ensure log directory exists."""
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            logger.debug(f"Log directory ensured: {LOG_DIR}")
        except Exception as e:
            logger.error(f"Failed to create log directory: {e}")
    
    def _init_log_file_path(self) -> None:
        """Initialize log file path with timestamp."""
        timestamp          = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_file_path = os.path.join(LOG_DIR, f"session_{timestamp}.log")
        self.log_path_line_edit.setText(self.log_file_path)
        logger.debug(f"Log file path initialized: {self.log_file_path}")
    
    def open_log_file(self) -> bool:
        """Open log file for writing.
        
        Returns:
            True if file opened successfully, False otherwise
        """
        if self.log_file_handle:
            logger.warning("Log file already open")
            return True
        
        try:
            # Ensure directory exists
            self._ensure_log_directory()
            
            # Open file in append mode
            self.log_file_handle = open(self.log_file_path, 'a', encoding='utf-8')
            
            # Write header
            self.log_file_handle.write(f"=== DoIP Diagnostic Session Log ===\n")
            self.log_file_handle.write(f"Started: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
            self.log_file_handle.write(f"{'=' * 50}\n\n")
            self.log_file_handle.flush()
            
            logger.info(f"Log file opened: {self.log_file_path}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to open log file: {e}")
            self.log_file_handle = None
            return False
    
    def close_log_file(self) -> None:
        """Close log file if open."""
        if self.log_file_handle:
            try:
                # Write footer
                self.log_file_handle.write(f"\n{'=' * 50}\n")
                self.log_file_handle.write(f"Ended: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                self.log_file_handle.write(f"=== End of Log ===\n")
                
                self.log_file_handle.close()
                logger.info(f"Log file closed: {self.log_file_path}")
            except Exception as e:
                logger.error(f"Error closing log file: {e}")
            finally:
                self.log_file_handle = None
    
    def set_log_file_path(self, path: str) -> None:
        """Set new log file path.
        
        Args:
            path: New log file path
        """
        # Close current file if open
        if self.log_file_handle:
            self.close_log_file()
        
        self.log_file_path = path
        self.log_path_line_edit.setText(path)
        logger.debug(f"Log file path set to: {path}")
        
        # Reopen if auto-save is enabled
        if self.auto_save_checkbox.isChecked():
            self.open_log_file()
    
    def on_auto_save_toggled(self, checked: bool) -> None:
        """Handle auto-save checkbox toggle.
        
        Args:
            checked: New checked state
        """
        if checked:
            self.open_log_file()
            logger.info(f"Auto-save log enabled: {self.log_file_path}")
        else:
            self.close_log_file()
            logger.info("Auto-save log disabled")
    
    def on_auto_scroll_toggled(self, checked: bool) -> None:
        """Handle auto-scroll checkbox toggle.
        
        Args:
            checked: New checked state
        """
        logger.debug(f"Auto scroll: {'enabled' if checked else 'disabled'}")
    
    def on_browse_log_path(self, parent_window) -> None:
        """Handle browse log path button click.
        
        Args:
            parent_window: Parent window for file dialog
        """
        from PyQt6.QtWidgets import QFileDialog
        
        # Get initial directory
        initial_dir = os.path.dirname(self.log_file_path) if self.log_file_path else LOG_DIR
        
        filename, _ = QFileDialog.getSaveFileName(
            parent_window,
            "Select Log File",
            os.path.join(initial_dir, f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"),
            "Log Files (*.log);;All Files (*)"
        )
        
        if filename:
            self.set_log_file_path(filename)
            logger.info(f"Log file path updated: {filename}")
