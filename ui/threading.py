"""Threading utilities for DoIP diagnostic tool.

This module provides thread workers for non-blocking UI operations.
All network operations (scan, connect, send/receive) must run in worker threads
to prevent blocking the Qt main event loop.
"""

from typing import Callable, Any
from PyQt6.QtCore import QThread, pyqtSignal

from utils.logger import get_logger

logger = get_logger(__name__)


class WorkerThread(QThread):
    """Generic worker thread for running functions in background.
    
    This thread executes a function with given arguments and emits the result
    when finished. Use this for any I/O operations that should not block the UI.
    
    Signals:
        finished: Emitted when function completes, carries the return value
        
    Example:
        >>> def scan_network():
        ...     return scan_devices()
        >>> worker = WorkerThread(scan_network)
        >>> worker.finished.connect(on_scan_finished)
        >>> worker.start()
    """
    
    finished = pyqtSignal(object)
    
    def __init__(self, function: Callable[..., Any], *args: Any) -> None:
        """Initialize worker thread.
        
        Args:
            function: Function to execute in background
            *args: Arguments to pass to function
        """
        super().__init__()
        self.function = function
        self.args = args
        
    def run(self) -> None:
        """Execute function and emit result.
        
        This method is called when the thread starts. It executes the stored
        function with stored arguments and emits the result via finished signal.
        Any exception will be caught and logged, but not propagated.
        """
        try:
            result = self.function(*self.args)
            self.finished.emit(result)
        except Exception as e:
            logger.error(f"Worker thread error: {e}", exc_info=True)
            # Emit None or error dict to signal failure
            self.finished.emit({"success": False, "error": str(e)})


class DoIPWorker(QThread):
    """Specialized worker for DoIP operations.
    
    This worker is designed for DoIP-specific tasks like connection,
    routing activation, and diagnostic message sending.
    
    Signals:
        finished: Emitted when operation completes with result dict
        progress: Emitted during long operations with status updates
    """
    
    finished = pyqtSignal(dict)
    progress = pyqtSignal(str)
    
    def __init__(self, operation: str, function: Callable[..., dict], *args: Any) -> None:
        """Initialize DoIP worker.
        
        Args:
            operation: Operation name for logging (e.g., "connect", "send")
            function: Function to execute, must return dict with 'success' key
            *args: Arguments to pass to function
        """
        super().__init__()
        self.operation = operation
        self.function = function
        self.args = args
        
    def run(self) -> None:
        """Execute DoIP operation and emit result.
        
        The function must return a dict with at least 'success' (bool) key.
        On exception, emits error result with success=False.
        """
        try:
            logger.debug(f"DoIP worker starting: {self.operation}")
            result = self.function(*self.args)
            
            if not isinstance(result, dict) or "success" not in result:
                logger.error(f"Invalid result format from {self.operation}: {result}")
                result = {"success": False, "error": "Invalid result format"}
                
            self.finished.emit(result)
            logger.debug(f"DoIP worker finished: {self.operation} - {result.get('success')}")
            
        except Exception as e:
            logger.error(f"DoIP worker error in {self.operation}: {e}", exc_info=True)
            self.finished.emit({
                "success": False,
                "error": str(e),
                "operation": self.operation
            })
