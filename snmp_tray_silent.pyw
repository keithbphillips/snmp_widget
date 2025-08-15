#!/usr/bin/env python3
"""
Silent launcher for SNMP Tray App - runs without console window
"""

import sys
import os

# Add the current directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

# Change to the script directory
os.chdir(current_dir)

try:
    # Import and run the main application
    import snmp_tray
    
    if __name__ == "__main__":
        app = snmp_tray.SNMPTrayApp()
        app.run()
except Exception as e:
    # Log error to file since we can't see console
    with open('startup_error.log', 'w') as f:
        f.write(f"Error starting SNMP Tray App: {str(e)}\n")
        import traceback
        f.write(traceback.format_exc())
    raise