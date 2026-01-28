"""UI Data classes for DoIP UDS Diagnostic Tool."""

from dataclasses import dataclass
from typing import List


@dataclass
class uiData_Config:
    """Configuration data for DoIP connection."""
    interface: str
    source_ip: str
    source_port: int
    target_ip: str
    target_port: int
    source_addr: int
    target_addr: int
    mac_address: str


class uiData_udsMessage:
    """UDS Message data with parsing and formatting capabilities."""
    
    def __init__(self, uds_message: bytes, uds_message_text: str):
        """
        Initialize UDS message.
        
        Args:
            uds_message: UDS message as bytes
            uds_message_text: Original text representation
        """
        self.uds_message = uds_message
        self.uds_message_text = uds_message_text
    
    @classmethod
    def from_hex_string(cls, hex_string: str) -> 'uiData_udsMessage':
        """
        Build UDS message from hex string.
        
        Args:
            hex_string: Hex string (e.g., "22 F1 90", "22F190", "0x22 0xF1 0x90")
            
        Returns:
            uiData_udsMessage instance
            
        Raises:
            ValueError: If hex string is invalid or empty
        """
        if not hex_string or not hex_string.strip():
            raise ValueError("Hex string is empty")
        
        # Normalize separators
        normalized = hex_string.replace('0x', '').replace('0X', '')
        normalized = normalized.replace(',', ' ').replace('-', ' ').replace(':', ' ')
        normalized = normalized.replace(' ', '')  # Remove all spaces
        
        if len(normalized) % 2 != 0:
            raise ValueError(f"Hex string must have even number of digits: {hex_string}")
        
        try:
            message_bytes = bytes.fromhex(normalized)
        except ValueError as e:
            raise ValueError(f"Invalid hex format: {hex_string} - {e}")
        
        return cls(uds_message=message_bytes, uds_message_text=hex_string)
    
    def to_hex_string(self, separator: str = ' ') -> str:
        """
        Convert UDS message bytes to hex string.
        
        Args:
            separator: Separator between hex bytes (default: ' ')
            
        Returns:
            Hex string representation (e.g., "22 F1 90")
        """
        return separator.join(f'{b:02X}' for b in self.uds_message)
    
    def __len__(self) -> int:
        """Return length of UDS message in bytes."""
        return len(self.uds_message)
    
    def __repr__(self) -> str:
        """String representation for debugging."""
        return f"uiData_udsMessage({self.to_hex_string()})"


@dataclass
class uiData:
    """Complete UI data snapshot."""
    config: uiData_Config
    uds_message: uiData_udsMessage
    log: str
    is_connected: bool
    interface_list: List[str]
