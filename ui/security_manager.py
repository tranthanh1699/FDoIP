"""Security Access Manager for UDS Service 0x27.

Handles automated seed-to-key flow with external key calculator.
"""

import os
import subprocess
from typing import Optional, Callable
from PyQt6.QtCore import QObject, pyqtSignal

from utils.logger import get_logger
from utils.config import SECA_TOOL_DIR

logger = get_logger(__name__)


class SecurityManager(QObject):
    """Manages security access (service 0x27) seed-to-key flow.
    
    Signals:
        log_message: Emitted when a log message should be displayed (message, type)
        send_message: Emitted when a UDS message should be sent (uds_bytes, description)
    """
    
    log_message = pyqtSignal(str, str)
    send_message = pyqtSignal(bytes, str)
    
    def __init__(self):
        super().__init__()
        self._state = {
            'active': False,
            'level': 0x01,
            'seed': None,
            'waiting_for': None  # 'seed' or 'unlock'
        }
    
    def start_unlock(self, level: int):
        """Start security unlock flow.
        
        Args:
            level: Security level (seed request subfunction)
        """
        self._state = {
            'active': True,
            'level': level,
            'seed': None,
            'waiting_for': 'seed'
        }
        
        self.log_message.emit(f"Starting security access for Level 0x{level:02X}...", "INFO")
        seed_request = bytes([0x27, level])
        self.send_message.emit(seed_request, f"Security Seed Request (27 {level:02X})")
    
    def handle_response(self, response: bytes):
        """Handle UDS response for security access.
        
        Args:
            response: UDS response bytes
        """
        if not self._state['active']:
            return
        
        try:
            if len(response) < 2:
                self._abort("Invalid response: too short")
                return
            
            # Negative response
            if response[0] == 0x7F:
                if len(response) >= 3 and response[1] == 0x27:
                    nrc = response[2]
                    self._abort(f"Negative Response (NRC: 0x{nrc:02X})")
                else:
                    self._abort("Negative Response")
                return
            
            # Positive response must be 0x67 (0x27 + 0x40)
            if response[0] != 0x67:
                self._abort(f"Unexpected response service: 0x{response[0]:02X}")
                return
            
            subfunction = response[1]
            
            # Handle seed response
            if self._state['waiting_for'] == 'seed':
                if subfunction != self._state['level']:
                    self._abort(f"Unexpected subfunction: 0x{subfunction:02X}")
                    return
                
                if len(response) < 3:
                    self._abort("Seed response too short")
                    return
                
                seed_bytes = response[2:]
                
                # Check if already unlocked
                if all(b == 0 for b in seed_bytes):
                    self.log_message.emit("Security already unlocked (seed = 0)", "INFO")
                    self._reset()
                    return
                
                self._state['seed'] = seed_bytes
                seed_hex = ' '.join(f'{b:02X}' for b in seed_bytes)
                self.log_message.emit(f"Received seed: {seed_hex}", "INFO")
                
                # Calculate and send key
                self._process_seed(seed_bytes)
            
            # Handle unlock response
            elif self._state['waiting_for'] == 'unlock':
                expected_sf = self._state['level'] + 1
                if subfunction != expected_sf:
                    self._abort(f"Unexpected unlock subfunction: 0x{subfunction:02X}")
                    return
                
                self.log_message.emit(f"Security unlock successful! (Level 0x{self._state['level']:02X})", "INFO")
                self._reset()
        
        except Exception as e:
            self._abort(f"Error processing response: {e}")
    
    def abort_if_active(self):
        """Abort security flow if active (called on errors)."""
        if self._state['active']:
            self._abort("Operation failed")
    
    def _process_seed(self, seed_bytes: bytes):
        """Calculate key from seed and send to ECU."""
        try:
            key_bytes = self._calculate_key(seed_bytes)
            
            if key_bytes is None:
                self._abort("Failed to calculate key")
                return
            
            key_hex = ' '.join(f'{b:02X}' for b in key_bytes)
            self.log_message.emit(f"Calculated key: {key_hex}", "INFO")
            
            # Send key
            level = self._state['level']
            key_message = bytes([0x27, level + 1]) + key_bytes
            self._state['waiting_for'] = 'unlock'
            self.send_message.emit(key_message, f"Security Send Key (27 {level+1:02X})")
            
        except Exception as e:
            self._abort(f"Error calculating/sending key: {e}")
    
    def _calculate_key(self, seed_bytes: bytes) -> Optional[bytes]:
        """Call external key calculator and parse result.
        
        Args:
            seed_bytes: Seed bytes from ECU
            
        Returns:
            Key bytes or None on error
        """
        exe_path = os.path.join(SECA_TOOL_DIR, "key_caculator.exe")
        
        if not os.path.exists(exe_path):
            self.log_message.emit(f"Key calculator not found: {exe_path}", "ERROR")
            return None
        
        try:
            hex_args = [f'0x{b:02X}' for b in seed_bytes]
            input_str = ' '.join(hex_args) + '\n'
            
            self.log_message.emit(f"Calling key calculator: {os.path.basename(exe_path)}", "INFO")
            logger.debug(f"Key calculator input: {input_str.strip()}")
            
            proc = subprocess.Popen(
                [exe_path],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            out, err = proc.communicate(input=input_str, timeout=10)
            
            if proc.returncode != 0:
                self.log_message.emit(f"Key calculator error: {err.strip()}", "ERROR")
                return None
            
            logger.debug(f"Key calculator output: {out}")
            
            key_bytes = self._parse_key(out)
            
            if key_bytes is None:
                self.log_message.emit("Failed to parse key from calculator output", "ERROR")
                logger.error(f"Calculator output: {out}")
                return None
            
            return key_bytes
            
        except subprocess.TimeoutExpired:
            self.log_message.emit("Key calculator timeout", "ERROR")
            return None
        except Exception as e:
            self.log_message.emit(f"Failed to run key calculator: {e}", "ERROR")
            logger.exception("Key calculator error")
            return None
    
    def _parse_key(self, output: str) -> Optional[bytes]:
        """Parse key from calculator output.
        
        Modify this method to support different tool output formats.
        
        Args:
            output: Tool stdout
            
        Returns:
            Key bytes or None
        """
        if not output:
            return None
        
        import re
        
        # Try "Key:" pattern
        match = re.search(r'Key\s*:\s*([0-9A-Fa-fx ]+)', output, re.IGNORECASE)
        if match:
            key_bytes = self._hex_to_bytes(match.group(1).strip())
            if key_bytes:
                return key_bytes
        
        # Try last line with hex values
        for line in reversed(output.strip().split('\n')):
            line = line.strip()
            if not line:
                continue
            
            key_bytes = self._hex_to_bytes(line)
            if key_bytes:
                return key_bytes
        
        return None
    
    def _hex_to_bytes(self, hex_str: str) -> Optional[bytes]:
        """Parse hex string to bytes."""
        try:
            hex_str = hex_str.strip()
            parts = hex_str.replace('0x', '').replace('0X', '').split()
            
            if not parts:
                return None
            
            if len(parts) > 1:
                return bytes([int(p, 16) for p in parts])
            
            hex_clean = parts[0].replace(' ', '')
            if len(hex_clean) % 2 != 0:
                return None
            
            return bytes.fromhex(hex_clean)
            
        except (ValueError, TypeError):
            return None
    
    def _abort(self, reason: str):
        """Abort flow and log error."""
        self.log_message.emit(f"Security unlock failed: {reason}", "ERROR")
        self._reset()
    
    def _reset(self):
        """Reset state."""
        self._state = {
            'active': False,
            'level': 0x01,
            'seed': None,
            'waiting_for': None
        }
