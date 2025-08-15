# TP-Link ER605 Router Monitor

A Windows system tray application for monitoring TP-Link ER605 router with WAN failover detection and Windows notifications.

## Features

- **WAN Failover Detection**: Automatically detects active WAN interface (WAN0/WAN1)
- **Windows Notifications**: Native Windows notifications when WAN interfaces change
- **System Tray Integration**: Runs silently in system tray with context menu
- **Real-time SNMP Monitoring**: Monitors router status, traffic, and interface states
- **Detailed Logging**: Comprehensive logging for troubleshooting
- **Easy Configuration**: Simple GUI for router settings

## Installation

1. Install Python 3.7+ 
2. Install dependencies:
```bash
pip install -r requirements.txt
```

## Running the Application

### For Development/Testing:
```bash
python snmp_tray.py
```

### For Silent Operation (Recommended):
Choose ONE of these startup methods:

1. **Startup Folder Compatible** (VBS - works from Windows startup):
   ```
   start_snmp_startup.vbs
   ```

2. **Simple Silent** (BAT - minimal console window):
   ```
   start_venv_silent.bat
   ```

### Troubleshooting Notifications:
If test notifications show as transparent popups instead of Windows notifications:
1. **Restart the app** to load the latest code changes
2. Check Windows notification settings (Settings > System > Notifications)
3. Ensure Focus Assist is not blocking notifications
4. Check the log file for detailed error messages

## System Tray Menu

Right-click the system tray icon to access:
- **ER605 Router Status**: View current router and WAN status
- **Configuration**: Set router IP, community string, and intervals  
- **Start/Stop Monitoring**: Control background monitoring
- **Test Connection**: Test SNMP connectivity
- **Test Notification**: Test Windows notification system
- **Quit**: Exit the application

## Configuration

**Default Router Settings:**
- Router IP: 192.168.68.1
- SNMP Community: public  
- SNMP Port: 161
- Refresh Interval: 30 seconds

Configuration is automatically saved to `snmp_config.json` and persists between sessions.

## Monitored Parameters

**WAN Interfaces:**
- WAN0 Status, Admin Status, Traffic, Errors
- WAN1 Status, Admin Status, Traffic, Errors
- Active WAN detection via traffic analysis

**System Information:**
- Router uptime, LAN status
- Interface change timestamps
- Traffic counters and rates

## Key Files

- `snmp_tray.py` - Main application
- `snmp_tray_silent.pyw` - Silent launcher (no console)
- `snmp_config.json` - Configuration file
- `interface_diagnostic.py` - Debugging tool for interface analysis
- `active_wan.py` - Standalone WAN detection utility

## Requirements

- Windows 10/11
- Python 3.7+
- TP-Link ER605 router with SNMP enabled
- Router configured with SNMP community string (default: public)