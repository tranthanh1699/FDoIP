import ipaddress
import socket
import subprocess
import re

def get_all_interfaces():
    """
    Parses `ipconfig` output on Windows to find active IPv4 interfaces.
    Returns a list of dicts: {'ip': str, 'mask': str, 'broadcast': str}
    """
    interfaces = []
    try:
        # Run ipconfig
        result = subprocess.run(['ipconfig'], capture_output=True, text=True)
        output = result.stdout
        
        # Regex to capture blocks. 
        # Windows ipconfig output is structured by adapter sections
        # We look for "IPv4 Address" and "Subnet Mask"
        
        current_ip = None
        current_mask = None
        
        # Iterate line by line to keep context of the adapter (though we just need the pairs)
        for line in output.splitlines():
            line = line.strip()
            if "IPv4 Address" in line:
                # Example: "   IPv4 Address. . . . . . . . . . . : 192.168.1.10"
                parts = line.split(':')
                if len(parts) > 1:
                    # Remove (Preferred) if present
                    current_ip = parts[1].strip().replace('(Preferred)', '')
            
            if "Subnet Mask" in line:
                parts = line.split(':')
                if len(parts) > 1:
                    current_mask = parts[1].strip()
                    
                    # If we have both, calculate broadcast and add to list
                    if current_ip and current_mask:
                        try:
                            # Calculate network
                            net = ipaddress.IPv4Network(f"{current_ip}/{current_mask}", strict=False)
                            broadcast = str(net.broadcast_address)
                            interfaces.append({
                                'ip': current_ip,
                                'mask': current_mask,
                                'broadcast': broadcast
                            })
                        except ValueError:
                            pass # Invalid IP/Mask combo
                        
                        # Reset for next adapter
                        current_ip = None
                        current_mask = None
                        
    except Exception as e:
        print(f"Error getting interfaces: {e}")
        
    return interfaces
