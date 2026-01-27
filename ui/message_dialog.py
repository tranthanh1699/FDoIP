"""Dialog for adding/editing message templates."""

from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLineEdit,
    QTextEdit,
    QPushButton,
    QDialogButtonBox,
    QCheckBox,
    QSpinBox,
)
from PyQt6.QtCore import Qt


class MessageDialog(QDialog):
    """Dialog for creating or editing a message template."""
    
    def __init__(self, parent=None, message_data=None):
        """
        Initialize message dialog.
        
        Args:
            parent: Parent widget
            message_data: Existing message data dict (for editing), or None (for new message)
        """
        super().__init__(parent)
        
        self.message_data = message_data or {}
        
        self.setWindowTitle("Add Message" if not message_data else "Edit Message")
        self.setMinimumWidth(500)
        
        self._init_ui()
        self._populate_fields()
        
    def _init_ui(self):
        """Initialize UI components."""
        layout = QVBoxLayout()
        
        # Form layout for inputs
        form_layout = QFormLayout()
        
        # Name field
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g., Read VIN")
        form_layout.addRow("Name:", self.name_edit)
        
        # Message field
        self.message_edit = QLineEdit()
        self.message_edit.setPlaceholderText("e.g., 22 F1 90 or 22F190")
        form_layout.addRow("Message (Hex):", self.message_edit)
        
        # Description field
        self.description_edit = QTextEdit()
        self.description_edit.setPlaceholderText("Optional description...")
        self.description_edit.setMaximumHeight(80)
        form_layout.addRow("Description:", self.description_edit)
        
        # Periodic checkbox
        self.periodic_check = QCheckBox("Enable periodic sending")
        form_layout.addRow("Periodic:", self.periodic_check)
        
        # Period field
        period_layout = QHBoxLayout()
        self.period_spin = QSpinBox()
        self.period_spin.setMinimum(50)
        self.period_spin.setMaximum(10000)
        self.period_spin.setValue(200)
        self.period_spin.setSuffix(" ms")
        self.period_spin.setEnabled(False)
        period_layout.addWidget(self.period_spin)
        period_layout.addStretch()
        form_layout.addRow("Period:", period_layout)
        
        # Connect periodic checkbox to enable/disable period input
        self.periodic_check.toggled.connect(self.period_spin.setEnabled)
        
        layout.addLayout(form_layout)
        
        # Button box
        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self._validate_and_accept)
        button_box.rejected.connect(self.reject)
        
        layout.addWidget(button_box)
        
        self.setLayout(layout)
        
    def _populate_fields(self):
        """Populate fields with existing data (for editing)."""
        if self.message_data:
            self.name_edit.setText(self.message_data.get("name", ""))
            self.message_edit.setText(self.message_data.get("message", ""))
            self.description_edit.setPlainText(self.message_data.get("description", ""))
            self.periodic_check.setChecked(self.message_data.get("periodic", False))
            self.period_spin.setValue(self.message_data.get("period_ms", 200))
    
    def _validate_and_accept(self):
        """Validate input and accept dialog."""
        name = self.name_edit.text().strip()
        message = self.message_edit.text().strip()
        
        # Name is optional, only message is required
        if not message:
            self.message_edit.setFocus()
            return
        
        # Validate hex format
        try:
            hex_str = message.replace('0x', '').replace('0X', '')
            hex_str = hex_str.replace(',', ' ').replace('-', ' ').replace(':', ' ')
            hex_str = hex_str.replace(' ', '')
            
            if len(hex_str) % 2 != 0:
                self.message_edit.setFocus()
                return
            
            bytes.fromhex(hex_str)
        except ValueError:
            self.message_edit.setFocus()
            return
        
        self.accept()
    
    def get_data(self):
        """
        Get message data from dialog.
        
        Returns:
            dict: Message data with keys: name, message, description, periodic, period_ms
        """
        name = self.name_edit.text().strip()
        message = self.message_edit.text().strip()
        
        return {
            "name": name if name else message[:20],  # Use first 20 chars of message as default name
            "message": message,
            "description": self.description_edit.toPlainText().strip(),
            "periodic": self.periodic_check.isChecked(),
            "period_ms": self.period_spin.value(),
        }
