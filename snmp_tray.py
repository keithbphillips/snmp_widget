import pystray
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from PIL import Image, ImageDraw
import threading
import time
import subprocess
import socket
import json
import os
import logging
from datetime import datetime

# Windows notifications
PLYER_AVAILABLE = False
TOAST_AVAILABLE = False
toaster = None

try:
    from plyer import notification
    PLYER_AVAILABLE = True
except ImportError:
    pass

try:
    from win10toast import ToastNotifier
    TOAST_AVAILABLE = True
    toaster = ToastNotifier()
except ImportError:
    pass

class SNMPTrayApp:
    def __init__(self):
        self.config_file = 'snmp_config.json'
        self.config = self.load_config()
        self.snmp_data = {}
        self.monitoring = False
        self.monitor_thread = None
        self.previous_traffic = {}
        self.previous_active_wan = None
        self.wan_change_history = []  # List to store last 6 WAN changes
        
        # Setup logging
        self.setup_logging()
        
    def setup_logging(self):
        """Setup debug logging for SNMP operations"""
        log_filename = f"snmp_debug_{datetime.now().strftime('%Y%m%d')}.log"
        
        # Configure logging with UTF-8 encoding for Windows
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler(log_filename, encoding='utf-8'),
                logging.StreamHandler()  # Also log to console
            ]
        )
        self.logger = logging.getLogger(__name__)
        self.logger.info("SNMP Tray App started - Info logging enabled")
        
        # Load WAN change history
        self.load_wan_history()
        
    def load_config(self):
        """Load configuration from file"""
        default_config = {
            'router_ip': '192.168.68.1',  # TP-Link ER605 IP
            'community': 'public',
            'port': 161,
            'refresh_interval': 30,
            'snmp_timeout': 15,  # Increased timeout for router response
            'device_model': 'TP-Link ER605',
            'oids': {
                # Basic System Information
                'Router Name': '1.3.6.1.2.1.1.5.0',           # sysName
                'Router Model': '1.3.6.1.2.1.1.1.0',          # sysDescr  
                'Uptime': '1.3.6.1.2.1.1.3.0',               # sysUpTime
                
                # Interface Monitoring (Based on your snmpwalk output)
                # Legacy eth0/eth1 references - these are now handled by Primary/Backup WAN
                # Left here as comments for reference:
                # 'eth0 Status': '1.3.6.1.2.1.2.2.1.8.1026',    # Physical eth0 (not actual WAN)
                # 'eth1 Status': '1.3.6.1.2.1.2.2.1.8.1027',    # Physical eth1 (not actual WAN)
                
                # CPU and Memory Information
                'CPU Load (Core 1)': '1.3.6.1.2.1.25.3.3.1.2.768', # hrProcessorLoad.768
                'CPU Load (Core 2)': '1.3.6.1.2.1.25.3.3.1.2.769', # hrProcessorLoad.769
                'Memory Total': '1.3.6.1.2.1.25.2.2.0',        # hrMemorySize
                'Memory Used': '1.3.6.1.2.1.25.2.3.1.6.1',     # hrStorageUsed.1 (Physical memory)
                
                # Bridge/LAN Interface
                'br-lan Status': '1.3.6.1.2.1.2.2.1.8.1036',  # ifOperStatus for br-lan (index 1036)
                
                # System Statistics
                'Interface Count': '1.3.6.1.2.1.2.1.0',       # ifNumber
            }
        }
        
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r') as f:
                    config = json.load(f)
                    # Ensure snmp_timeout exists in loaded config
                    if 'snmp_timeout' not in config:
                        config['snmp_timeout'] = 10
                    return config
            except Exception as e:
                if hasattr(self, 'logger'):
                    self.logger.error(f"Failed to load config file: {str(e)}")
                return default_config
        else:
            if hasattr(self, 'logger'):
                self.logger.info(f"Config file {self.config_file} not found, using defaults")
        
        return default_config
    
    def save_config(self):
        """Save configuration to file"""
        with open(self.config_file, 'w') as f:
            json.dump(self.config, f, indent=4)
    
    def load_wan_history(self):
        """Load WAN change history from file"""
        history_file = 'wan_change_history.json'
        try:
            if os.path.exists(history_file):
                with open(history_file, 'r') as f:
                    self.wan_change_history = json.load(f)
                    self.logger.info(f"Loaded {len(self.wan_change_history)} WAN change history entries")
            else:
                self.wan_change_history = []
                self.logger.info("No WAN change history file found, starting with empty history")
        except Exception as e:
            self.logger.error(f"Error loading WAN change history: {str(e)}")
            self.wan_change_history = []
    
    def save_wan_history(self):
        """Save WAN change history to file"""
        history_file = 'wan_change_history.json'
        try:
            with open(history_file, 'w') as f:
                json.dump(self.wan_change_history, f, indent=2)
            self.logger.debug(f"Saved {len(self.wan_change_history)} WAN change history entries")
        except Exception as e:
            self.logger.error(f"Error saving WAN change history: {str(e)}")
    
    def add_wan_change(self, from_status, to_status):
        """Add a WAN change to the history"""
        try:
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # Extract WAN interface from status strings
            def extract_wan_interface(status):
                if "WAN0" in status and ("ACTIVE" in status or "LIKELY" in status):
                    return "WAN0"
                elif "WAN1" in status and ("ACTIVE" in status or "LIKELY" in status):
                    return "WAN1"
                elif "Both WAN interfaces down" in status:
                    return "None"
                else:
                    return "Unknown"
            
            from_wan = extract_wan_interface(from_status)
            to_wan = extract_wan_interface(to_status)
            
            # Don't record if there's no actual WAN interface change
            if from_wan == to_wan:
                self.logger.debug(f"No actual WAN interface change ({from_wan} -> {to_wan}), skipping history entry")
                return
            
            # Create description based on the transition
            if from_wan == "None" and to_wan in ["WAN0", "WAN1"]:
                description = f"Connection restored to {to_wan}"
            elif from_wan in ["WAN0", "WAN1"] and to_wan == "None":
                description = f"Connection lost from {from_wan}"
            elif from_wan in ["WAN0", "WAN1"] and to_wan in ["WAN0", "WAN1"] and from_wan != to_wan:
                primary_secondary = {"WAN0": "Primary", "WAN1": "Secondary"}
                description = f"Switched from {primary_secondary.get(from_wan, from_wan)} to {primary_secondary.get(to_wan, to_wan)}"
            else:
                description = f"Status change: {from_wan} → {to_wan}"
            
            # Create history entry
            change_entry = {
                "timestamp": timestamp,
                "from_status": from_status,
                "to_status": to_status,
                "from_wan": from_wan,
                "to_wan": to_wan,
                "description": description
            }
            
            # Add to history (keep only last 6 entries)
            self.wan_change_history.append(change_entry)
            if len(self.wan_change_history) > 6:
                self.wan_change_history = self.wan_change_history[-6:]
            
            # Save to file
            self.save_wan_history()
            
            self.logger.info(f"Added WAN change to history: {description} at {timestamp}")
            
        except Exception as e:
            self.logger.error(f"Error adding WAN change to history: {str(e)}")
    
    def create_icon_image(self):
        """Create TP-Link ER605 themed icon for the system tray"""
        image = Image.new('RGB', (64, 64), color='#0066cc')  # TP-Link blue
        draw = ImageDraw.Draw(image)
        draw.rectangle([8, 8, 56, 56], fill='white')
        # Draw router-like shape
        draw.rectangle([16, 24, 48, 32], fill='#0066cc')
        draw.text((18, 35), 'ER605', fill='#0066cc', font_size=10)
        return image
    
    def snmp_get(self, oid):
        """Perform SNMP GET request using snmpget command"""
        start_time = time.time()
        self.logger.debug(f"Starting SNMP GET request for OID: {oid}")
        self.logger.debug(f"Target: {self.config['router_ip']}:{self.config['port']}")
        self.logger.debug(f"Community: {self.config['community']}")
        
        try:
            # Build command string for shell execution
            cmd_str = f'snmpget -v2c -c {self.config["community"]} {self.config["router_ip"]}:{self.config["port"]} {oid}'
            
            self.logger.debug(f"Executing command: {cmd_str}")
            
            try:
                timeout_value = self.config.get('snmp_timeout', 10)
                self.logger.debug(f"Using SNMP timeout: {timeout_value} seconds")
                
                # Use shell=True and proper environment for Windows
                result = subprocess.run(
                    cmd_str, 
                    capture_output=True, 
                    text=True, 
                    timeout=timeout_value,
                    shell=True,  # This helps with Windows command execution
                    stdin=subprocess.DEVNULL,  # Prevent waiting for input
                    env=os.environ.copy()  # Use current environment
                )
                elapsed_time = time.time() - start_time
                
                self.logger.debug(f"Command completed in {elapsed_time:.2f} seconds")
                self.logger.debug(f"Return code: {result.returncode}")
                self.logger.debug(f"STDOUT: {result.stdout}")
                self.logger.debug(f"STDERR: {result.stderr}")
                
                if result.returncode == 0:
                    output = result.stdout.strip()
                    self.logger.debug(f"Successful SNMP response: {output}")
                    
                    # Parse the output to extract the value
                    if '=' in output:
                        value_part = output.split('=', 1)[1].strip()
                        self.logger.debug(f"Extracted value part: {value_part}")
                        
                        # Clean up common SNMP type prefixes
                        original_value = value_part
                        for prefix in ['STRING:', 'INTEGER:', 'Gauge32:', 'Counter32:', 'TimeTicks:']:
                            if value_part.startswith(prefix):
                                value_part = value_part[len(prefix):].strip()
                                self.logger.debug(f"Removed prefix '{prefix}': {value_part}")
                                break
                        
                        # Remove quotes if present
                        if value_part.startswith('"') and value_part.endswith('"'):
                            value_part = value_part[1:-1]
                            self.logger.debug(f"Removed quotes: {value_part}")
                        
                        self.logger.info(f"OID {oid} resolved to: {value_part} (elapsed: {elapsed_time:.2f}s)")
                        return value_part
                    
                    self.logger.info(f"OID {oid} raw response: {output} (elapsed: {elapsed_time:.2f}s)")
                    return output
                else:
                    error_msg = f"SNMP Error: {result.stderr.strip()}"
                    self.logger.error(f"SNMP command failed: {error_msg} (elapsed: {elapsed_time:.2f}s)")
                    return error_msg
                    
            except subprocess.TimeoutExpired:
                elapsed_time = time.time() - start_time
                timeout_value = self.config.get('snmp_timeout', 10)
                timeout_msg = "Timeout: SNMP request timed out"
                self.logger.error(f"SNMP request timed out after {elapsed_time:.2f}s (configured timeout: {timeout_value}s)")
                self.logger.error(f"Target: {self.config['router_ip']}:{self.config['port']}, OID: {oid}")
                
                # Log additional diagnostic information
                self.logger.debug("Timeout diagnostics:")
                self.logger.debug(f"  - Router IP: {self.config['router_ip']}")
                self.logger.debug(f"  - SNMP Port: {self.config['port']}")
                self.logger.debug(f"  - Community: {self.config['community']}")
                self.logger.debug(f"  - OID: {oid}")
                self.logger.debug(f"  - Command: {cmd_str}")
                
                # Test basic network connectivity
                self.logger.debug("Testing basic network connectivity...")
                connectivity_result = self.test_connectivity()
                self.logger.debug(f"Connectivity test result: {connectivity_result}")
                
                return timeout_msg
                
            except FileNotFoundError:
                self.logger.warning("snmpget command not found, trying pysnmp library")
                # snmpget not available, try pysnmp library
                return self.pysnmp_get(oid)
                
        except Exception as e:
            elapsed_time = time.time() - start_time
            error_msg = f"Exception: {str(e)}"
            self.logger.error(f"Exception in snmp_get: {error_msg} (elapsed: {elapsed_time:.2f}s)")
            self.logger.exception("Full exception details:")
            return error_msg
    
    def determine_active_wan(self):
        """Determine which WAN interface is currently active for routing"""
        try:
            # Get interface status
            wan1_up = 'Up' in str(self.snmp_data.get('WAN1 Status', ''))
            wan0_up = 'Up' in str(self.snmp_data.get('WAN0 Status', ''))
            
            self.logger.info(f"Interface status - WAN1: {wan1_up}, WAN0: {wan0_up}")
            
            # Method 1: Analyze traffic patterns to determine active interface
            wan1_out = 0
            wan0_out = 0
            
            # Get current traffic values
            wan1_out_raw = None
            wan0_out_raw = None
            
            for name, oid in self.config['oids'].items():
                if name == 'WAN1 Bytes Out':
                    result = self.snmp_get(oid)
                    wan1_out_raw = result
                    try:
                        wan1_out = int(result)
                    except:
                        self.logger.warning(f"Failed to parse WAN1 traffic: {result}")
                        pass
                elif name == 'WAN0 Bytes Out':
                    result = self.snmp_get(oid)
                    wan0_out_raw = result
                    try:
                        wan0_out = int(result)
                    except:
                        self.logger.warning(f"Failed to parse WAN0 traffic: {result}")
                        pass
            
            self.logger.debug(f"Traffic analysis - WAN1: {wan1_out} bytes, WAN0: {wan0_out} bytes")
            
            # Calculate traffic rates if we have previous data
            wan1_rate = 0
            wan0_rate = 0
            
            if 'wan1_out' in self.previous_traffic and 'wan0_out' in self.previous_traffic:
                wan1_rate = wan1_out - self.previous_traffic['wan1_out']
                wan0_rate = wan0_out - self.previous_traffic['wan0_out']
                self.logger.debug(f"Traffic rates - WAN1: {wan1_rate} bytes/cycle, WAN0: {wan0_rate} bytes/cycle")
            
            # Store current values for next calculation
            self.previous_traffic['wan1_out'] = wan1_out
            self.previous_traffic['wan0_out'] = wan0_out
            
            # Method 2: Check routing table (following active_wan.py approach)
            next_hop = str(self.snmp_data.get('Default Route Next Hop', ''))
            route_ifindex = str(self.snmp_data.get('Default Route Interface', ''))
            wan_ip = str(self.snmp_data.get('WAN IP (169.254.11.22)', ''))
            
            self.logger.info(f"Routing info - Next hop: {next_hop}, Route ifIndex: {route_ifindex}, WAN IP: {wan_ip}")
            
            # Direct routing table check (most reliable method)
            if route_ifindex == '1038':
                return "WAN1 ACTIVE (Routing table)"
            elif route_ifindex == '1037':
                return "WAN0 ACTIVE (Routing table)"
            elif route_ifindex == '10':
                # Virtual interface 10 - need to determine which physical interface it uses
                self.logger.info(f"Default route uses virtual interface 10, analyzing traffic to determine physical interface")
            else:
                self.logger.warning(f"Unknown route interface index: {route_ifindex}")
            
            # Final determination with clear logging
            self.logger.info(f"WAN determination - WAN1: {wan1_out/1000000:.1f}MB ({wan1_up}), WAN0: {wan0_out/1000000:.1f}MB ({wan0_up})")
            
            # Check for SNMP errors or missing data
            wan1_has_errors = 'Error' in str(wan1_out_raw) or 'error' in str(wan1_out_raw).lower()
            wan0_has_errors = 'Error' in str(wan0_out_raw) or 'error' in str(wan0_out_raw).lower()
            
            self.logger.info(f"Raw traffic data - WAN1: {wan1_out_raw}, WAN0: {wan0_out_raw}")
            
            # Count how many interfaces are up
            interfaces_up = sum([wan1_up, wan0_up])
            
            # Status-based determination (most reliable method)
            if interfaces_up == 0:
                return "❌ Both WAN interfaces down"
            elif interfaces_up == 1:
                if wan1_up:
                    return "WAN1 ACTIVE - Only interface up"
                elif wan0_up:
                    return "WAN0 ACTIVE - Only interface up"
            
            # Both interfaces up - use traffic analysis to determine active one
            # Check for significant traffic difference that would indicate the active interface
            if wan1_out > wan0_out * 5 and wan1_out > 1000000:  # WAN1 has 5x more traffic and > 1MB
                return f"WAN1 ACTIVE - High traffic ({wan1_out/1000000:.0f}MB vs {wan0_out/1000000:.0f}MB)"
            elif wan0_out > wan1_out * 5 and wan0_out > 1000000:  # WAN0 has 5x more traffic and > 1MB  
                return f"WAN0 ACTIVE - High traffic ({wan0_out/1000000:.0f}MB vs {wan1_out/1000000:.0f}MB)"
            elif wan1_out > wan0_out and wan1_out > 100000:  # WAN1 has more traffic and > 100KB
                return f"WAN1 LIKELY ACTIVE - More traffic ({wan1_out/1000000:.0f}MB vs {wan0_out/1000000:.0f}MB)"
            elif wan0_out > wan1_out and wan0_out > 100000:  # WAN0 has more traffic and > 100KB
                return f"WAN0 LIKELY ACTIVE - More traffic ({wan0_out/1000000:.0f}MB vs {wan1_out/1000000:.0f}MB)"
            else:
                # Traffic is similar - show comparison and indicate uncertainty
                return f"Status unclear - Both up, similar traffic (WAN1: {wan1_out/1000000:.0f}MB, WAN0: {wan0_out/1000000:.0f}MB)"
                    
        except Exception as e:
            self.logger.error(f"Error determining active WAN: {str(e)}")
            return "❓ WAN detection failed"
    
    def show_windows_notification(self, wan_status):
        """Show Windows native notification for WAN status changes"""
        try:
            self.logger.info(f"Starting Windows notification for: {wan_status}")
            self.logger.debug(f"Notification libraries available - Plyer: {PLYER_AVAILABLE}, Toast: {TOAST_AVAILABLE}")
            
            # Determine the message and icon based on WAN status
            # WAN0 = Primary, WAN1 = Secondary/Backup
            if "WAN0 ACTIVE" in wan_status:
                title = "WAN Changed to Primary"
                message = f"Router switched to WAN0 (Primary)\n{wan_status}"
                icon_path = None  # Use default app icon
            elif "WAN1 ACTIVE" in wan_status:
                title = "WAN Changed to Secondary"
                message = f"Router switched to WAN1 (Secondary/Backup)\n{wan_status}"
                icon_path = None  # Use default app icon
            else:
                title = "WAN Status Changed"
                message = wan_status
                icon_path = None
            
            self.logger.debug(f"Notification title: {title}, message: {message}")
            
            # Try notification methods in order of preference
            notification_sent = False
            
            # Method 1: Try win10toast (Windows-specific, best for Windows)
            if not notification_sent and TOAST_AVAILABLE and toaster:
                self.logger.debug("Attempting win10toast notification...")
                try:
                    toaster.show_toast(
                        title=title,
                        msg=message,
                        duration=10,
                        threaded=True
                    )
                    notification_sent = True
                    self.logger.info(f"SUCCESS: Windows notification sent via win10toast: {title}")
                except Exception as e:
                    self.logger.warning(f"Win10toast notification failed: {str(e)}")
            else:
                if not TOAST_AVAILABLE:
                    self.logger.debug("Win10toast not available, skipping...")
                if not toaster:
                    self.logger.debug("Toaster object not initialized, skipping...")
            
            # Method 2: Try plyer (cross-platform, fallback)
            if not notification_sent and PLYER_AVAILABLE:
                self.logger.debug("Attempting plyer notification...")
                try:
                    notification.notify(
                        title=title,
                        message=message,
                        app_name="TP-Link ER605 Monitor",
                        timeout=10
                    )
                    notification_sent = True
                    self.logger.info(f"SUCCESS: Windows notification sent via plyer: {title}")
                except Exception as e:
                    self.logger.warning(f"Plyer notification failed: {str(e)}")
            else:
                if not PLYER_AVAILABLE:
                    self.logger.debug("Plyer not available, skipping...")
            
            # Log result
            if not notification_sent:
                self.logger.error(f"All Windows notification methods failed for: {title}")
            else:
                self.logger.info(f"Notification successfully sent: {title}")
            
        except Exception as e:
            self.logger.error(f"Error in Windows notification system: {str(e)}")
    
    def show_wan_change_popup(self, wan_status):
        """Show popup notification when WAN status changes (fallback method)"""
        def create_popup():
            try:
                # Create a simple popup window
                popup = tk.Tk()
                popup.title("WAN Status Changed")
                popup.geometry("350x120")
                popup.resizable(False, False)
                
                # Keep on top and center the window
                popup.attributes("-topmost", True)
                popup.lift()
                popup.focus_force()
                
                # Center the window on screen
                popup.update_idletasks()
                x = (popup.winfo_screenwidth() // 2) - (popup.winfo_width() // 2)
                y = (popup.winfo_screenheight() // 2) - (popup.winfo_height() // 2)
                popup.geometry(f"+{x}+{y}")
                
                # Determine the message and color based on WAN status
                # WAN0 = Primary, WAN1 = Secondary/Backup
                if "WAN0 ACTIVE" in wan_status:
                    message = "WAN Status Changed to Primary"
                    bg_color = "#4CAF50"  # Green
                    icon = "✓"
                elif "WAN1 ACTIVE" in wan_status:
                    message = "WAN Status Changed to Secondary"
                    bg_color = "#FF9800"  # Orange
                    icon = "⚠"
                else:
                    message = "WAN Status Changed"
                    bg_color = "#2196F3"  # Blue
                    icon = "ℹ"
                
                popup.configure(bg=bg_color)
                
                # Icon and main message
                icon_label = tk.Label(popup, text=icon, font=("Arial", 20), 
                                     bg=bg_color, fg="white")
                icon_label.pack(pady=(10, 5))
                
                msg_label = tk.Label(popup, text=message, font=("Arial", 12, "bold"), 
                                    bg=bg_color, fg="white")
                msg_label.pack(pady=(0, 5))
                
                # Detail message
                detail_label = tk.Label(popup, text=wan_status, font=("Arial", 9), 
                                       bg=bg_color, fg="white")
                detail_label.pack(pady=(0, 10))
                
                # Auto-close after 5 seconds
                def auto_close():
                    try:
                        popup.destroy()
                    except:
                        pass
                
                popup.after(5000, auto_close)  # Close after 5 seconds
                
                # Allow click to close
                def close_popup(event=None):
                    popup.destroy()
                
                popup.bind("<Button-1>", close_popup)
                for widget in [icon_label, msg_label, detail_label]:
                    widget.bind("<Button-1>", close_popup)
                
                popup.mainloop()
                
            except Exception as e:
                self.logger.error(f"Error showing WAN change popup: {str(e)}")
        
        # Run popup in separate thread to avoid blocking
        threading.Thread(target=create_popup, daemon=True).start()
    
    def format_snmp_value(self, key, value):
        """Format SNMP values specifically for ER605 display"""
        try:
            # Handle interface status codes
            if 'Status' in key:
                status_map = {
                    '1': '🟢 Up',
                    '2': '🔴 Down', 
                    '3': '🟡 Testing',
                    '4': '🔴 Unknown',
                    '5': '🟡 Dormant',
                    '6': '🔴 Not Present',
                    '7': '🔴 Lower Layer Down',
                    'up(1)': '🟢 Up',
                    'down(2)': '🔴 Down',
                    'testing(3)': '🟡 Testing',
                    'unknown(4)': '🔴 Unknown',
                    'dormant(5)': '🟡 Dormant',
                    'notPresent(6)': '🔴 Not Present',
                    'lowerLayerDown(7)': '🔴 Lower Layer Down'
                }
                
                # Clean the value and try different formats
                clean_value = str(value).strip().lower()
                
                # Try exact match first
                if clean_value in status_map:
                    return status_map[clean_value]
                
                # Try to extract just the number from formats like "up(1)"
                import re
                match = re.search(r'\((\d+)\)', clean_value)
                if match:
                    num = match.group(1)
                    return status_map.get(num, f'Status {num}')
                
                # Try direct number match
                return status_map.get(clean_value, f'🔍 {value}')
            
            # Handle uptime (convert timeticks to readable format)
            elif key == 'Uptime':
                try:
                    # Handle both "Timeticks: (543743) 1:30:37.43" and raw numbers
                    value_str = str(value)
                    
                    # Extract ticks from "Timeticks: (543743)" format
                    import re
                    tick_match = re.search(r'\((\d+)\)', value_str)
                    if tick_match:
                        ticks = int(tick_match.group(1))
                    else:
                        ticks = int(value)
                    
                    seconds = ticks // 100
                    days = seconds // 86400
                    hours = (seconds % 86400) // 3600
                    minutes = (seconds % 3600) // 60
                    return f"{days}d {hours}h {minutes}m"
                except:
                    return str(value)
            
            # Handle default route information
            elif 'Default Route' in key:
                if 'Interface' in key:
                    # Map interface index to eth interface
                    interface_map = {
                        '10': '🌐 Virtual WAN',
                        '1038': '🔗 WAN1 (default/eth1.4093)',
                        '1037': '🔗 WAN0 (default/eth1.4094)',
                        '11': '🏠 LAN Interface'
                    }
                    return interface_map.get(str(value).strip(), f'Interface {value}')
                elif 'Next Hop' in key:
                    return f"🎯 {value}"
                else:
                    return str(value)
            
            # Handle byte counters (convert to MB/GB)
            elif 'Bytes' in key:
                try:
                    bytes_val = int(value)
                    if bytes_val > 1073741824:  # > 1GB
                        return f"{bytes_val / 1073741824:.2f} GB"
                    elif bytes_val > 1048576:  # > 1MB
                        return f"{bytes_val / 1048576:.2f} MB"
                    elif bytes_val > 1024:     # > 1KB
                        return f"{bytes_val / 1024:.2f} KB"
                    else:
                        return f"{bytes_val} bytes"
                except:
                    return value
            
            # Handle packet counters
            elif 'Packets' in key:
                try:
                    packets = int(value)
                    if packets > 1000000:
                        return f"{packets / 1000000:.2f}M packets"
                    elif packets > 1000:
                        return f"{packets / 1000:.2f}K packets"
                    else:
                        return f"{packets} packets"
                except:
                    return value
            
            # Handle interface speed (convert to Mbps)
            elif 'Speed' in key:
                try:
                    speed = int(value)
                    if speed >= 1000000000:  # Gbps
                        return f"{speed / 1000000000:.1f} Gbps"
                    elif speed >= 1000000:  # Mbps
                        return f"{speed / 1000000:.0f} Mbps"
                    else:
                        return f"{speed} bps"
                except:
                    return value
            
            # Handle CPU load percentage
            elif 'CPU Load' in key:
                try:
                    cpu_percent = int(value)
                    if cpu_percent <= 25:
                        return f"🟢 {cpu_percent}%"
                    elif cpu_percent <= 50:
                        return f"🟡 {cpu_percent}%"
                    elif cpu_percent <= 75:
                        return f"🟠 {cpu_percent}%"
                    else:
                        return f"🔴 {cpu_percent}%"
                except:
                    return f"{value}%"
            
            # Handle memory (convert KB to MB)
            elif 'Memory' in key:
                try:
                    # Handle both "254076 KBytes" and raw numbers
                    value_str = str(value).replace(' KBytes', '').replace(' KB', '').strip()
                    kb_value = int(value_str)
                    mb_value = kb_value / 1024
                    
                    if 'Total' in key:
                        return f"{mb_value:.0f} MB"
                    else:  # Used memory
                        return f"{mb_value:.0f} MB"
                except:
                    return f"{value}"
            
            # Handle interface count
            elif key == 'Interface Count':
                return f"{value} interfaces"
                
            # Default formatting
            else:
                return str(value).strip()
                
        except Exception as e:
            self.logger.warning(f"Error formatting value for {key}: {str(e)}")
            return str(value)
    
    def test_connectivity(self):
        """Test basic network connectivity to the SNMP target"""
        try:
            self.logger.debug(f"Testing connectivity to {self.config['router_ip']}:{self.config['port']}")
            
            # Test basic socket connectivity
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(5)
            
            start_time = time.time()
            result = sock.connect_ex((self.config['router_ip'], self.config['port']))
            elapsed = time.time() - start_time
            sock.close()
            
            if result == 0:
                self.logger.debug(f"UDP socket connection successful in {elapsed:.2f}s")
                return f"Network reachable (UDP connect: {elapsed:.2f}s)"
            else:
                self.logger.debug(f"UDP socket connection failed with code {result} after {elapsed:.2f}s")
                return f"Network connection failed (code: {result})"
                
        except socket.timeout:
            self.logger.debug("Socket connection timed out")
            return "Connection timeout"
        except Exception as e:
            self.logger.debug(f"Connectivity test exception: {str(e)}")
            return f"Test failed: {str(e)}"

    def simple_network_test(self):
        """Simple network connectivity test when SNMP tools aren't available"""
        self.logger.debug("Performing simple network test (SNMP tools not available)")
        
        try:
            # Test basic connectivity
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(5)
            
            start_time = time.time()
            # Try to connect to SNMP port
            result = sock.connect_ex((self.config['router_ip'], self.config['port']))
            elapsed = time.time() - start_time
            sock.close()
            
            self.logger.debug(f"Simple network test completed in {elapsed:.2f}s, result code: {result}")
            
            if result == 0:
                msg = f"Network reachable (SNMP tools not installed, connect time: {elapsed:.2f}s)"
                self.logger.info(msg)
                return msg
            else:
                msg = f"Network unreachable (error code: {result})"
                self.logger.warning(msg)
                return msg
                
        except Exception as e:
            error_msg = f"Network test failed: {str(e)}"
            self.logger.error(error_msg)
            return error_msg
    
    def monitor_snmp(self):
        """Background thread to monitor SNMP data"""
        self.logger.info("Starting SNMP monitoring loop")
        self.logger.debug(f"Monitoring configuration:")
        self.logger.debug(f"  - Target: {self.config['router_ip']}:{self.config['port']}")
        self.logger.debug(f"  - Community: {self.config['community']}")
        self.logger.debug(f"  - Refresh interval: {self.config['refresh_interval']} seconds")
        self.logger.debug(f"  - OIDs to monitor: {len(self.config['oids'])}")
        
        for name, oid in self.config['oids'].items():
            self.logger.debug(f"    - {name}: {oid}")
        
        while self.monitoring:
            cycle_start_time = time.time()
            self.logger.debug(f"Starting monitoring cycle at {datetime.now().strftime('%H:%M:%S')}")
            
            try:
                for name, oid in self.config['oids'].items():
                    self.logger.debug(f"Querying {name} ({oid})")
                    result = self.snmp_get(oid)
                    # Format the result for ER605 display
                    formatted_result = self.format_snmp_value(name, result)
                    self.snmp_data[name] = formatted_result
                    self.logger.debug(f"{name}: {result} -> {formatted_result}")
                
                # Determine active WAN interface - make this very prominent
                active_wan = self.determine_active_wan()
                if active_wan:
                    self.snmp_data['🎯 ACTIVE WAN INTERFACE'] = active_wan
                    self.logger.info(f"Active WAN determined: {active_wan}")
                    
                    # Check for WAN status change and show notification
                    self.logger.info(f"Checking WAN change: previous='{self.previous_active_wan}', current='{active_wan}'")
                    
                    if self.previous_active_wan is not None and self.previous_active_wan != active_wan:
                        # Extract the main status (ignore details after the dash)
                        current_main_status = active_wan.split(' - ')[0] if ' - ' in active_wan else active_wan
                        previous_main_status = self.previous_active_wan.split(' - ')[0] if ' - ' in self.previous_active_wan else self.previous_active_wan
                        
                        self.logger.info(f"WAN STATUS CHANGE DETECTED: '{self.previous_active_wan}' -> '{active_wan}'")
                        self.logger.info(f"Current main status: '{current_main_status}', Previous main status: '{previous_main_status}'")
                        
                        # Add to WAN change history
                        self.add_wan_change(self.previous_active_wan, active_wan)
                        
                        # Determine which WAN is active in each status
                        def get_active_wan_interface(status):
                            if "WAN0" in status and ("ACTIVE" in status or "LIKELY" in status):
                                return "WAN0"
                            elif "WAN1" in status and ("ACTIVE" in status or "LIKELY" in status):
                                return "WAN1"
                            else:
                                return "UNKNOWN"
                        
                        current_wan = get_active_wan_interface(current_main_status)
                        previous_wan = get_active_wan_interface(previous_main_status)
                        
                        self.logger.info(f"WAN interface analysis: previous='{previous_wan}', current='{current_wan}'")
                        
                        # Show notification if the active WAN interface changed
                        if current_wan != previous_wan and current_wan != "UNKNOWN" and previous_wan != "UNKNOWN":
                            self.logger.info(f"TRIGGERING NOTIFICATION: Active WAN changed from {previous_wan} to {current_wan}")
                            self.logger.info(f"Full status change: '{previous_main_status}' -> '{current_main_status}'")
                            # Try Windows notification first, fallback to popup
                            self.show_windows_notification(active_wan)
                        else:
                            self.logger.info(f"No significant WAN interface change: {previous_wan} -> {current_wan}")
                    elif self.previous_active_wan is None:
                        self.logger.info(f"First WAN status detected: {active_wan} (no notification on startup)")
                    else:
                        self.logger.info(f"No WAN status change (still: {active_wan})")
                    
                    # Update previous status
                    self.previous_active_wan = active_wan
                    
                cycle_elapsed = time.time() - cycle_start_time
                self.logger.info(f"Monitoring cycle completed in {cycle_elapsed:.2f}s, sleeping for {self.config['refresh_interval']}s")
                
                time.sleep(self.config['refresh_interval'])
                
            except Exception as e:
                error_msg = str(e)
                self.snmp_data['Error'] = error_msg
                self.logger.error(f"Exception in monitoring loop: {error_msg}")
                self.logger.exception("Full monitoring exception details:")
                time.sleep(5)
    
    def show_status_window(self):
        """Show SNMP status in a window with auto-refresh"""
        def create_status_window():
            root = tk.Tk()
            root.title("TP-Link ER605 Router Status")
            root.geometry("700x500")  # Increased size for WAN change history
            root.protocol("WM_DELETE_WINDOW", root.destroy)
            
            # Create treeview for data display
            tree = ttk.Treeview(root, columns=('Value',), show='tree headings')
            tree.heading('#0', text='Parameter')
            tree.heading('Value', text='Value')
            
            # Initial data load
            self.refresh_status_display(tree)
            
            tree.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
            
            # Status label for last update time
            status_label = tk.Label(root, text="Last updated: Starting...", fg="gray")
            status_label.pack(pady=(0, 5))
            
            # Refresh button
            refresh_btn = ttk.Button(root, text="Manual Refresh", 
                                    command=lambda: self.refresh_status_display(tree, status_label))
            refresh_btn.pack(pady=5)
            
            # Auto-refresh function
            def auto_refresh():
                if not root.winfo_exists():
                    return  # Window was closed, stop refreshing
                try:
                    self.refresh_status_display(tree, status_label)
                    # Schedule next refresh (use same interval as monitoring)
                    refresh_interval_ms = self.config.get('refresh_interval', 30) * 1000
                    root.after(refresh_interval_ms, auto_refresh)
                except:
                    pass  # Window might be closing
            
            # Start auto-refresh after initial display
            refresh_interval_ms = self.config.get('refresh_interval', 30) * 1000
            root.after(refresh_interval_ms, auto_refresh)
            
            root.mainloop()
        
        # Run in separate thread to avoid blocking
        threading.Thread(target=create_status_window, daemon=True).start()
    
    def refresh_status_display(self, tree, status_label=None):
        """Refresh SNMP data display in the status window"""
        import datetime
        
        # Clear existing items
        for item in tree.get_children():
            tree.delete(item)
        
        # Use existing snmp_data from monitoring thread, or fetch fresh if needed
        if not self.snmp_data or not self.monitoring:
            # Fetch fresh data if monitoring isn't running
            for name, oid in self.config['oids'].items():
                result = self.snmp_get(oid)
                formatted_result = self.format_snmp_value(name, result)
                self.snmp_data[name] = formatted_result
        
        # Determine active WAN interface
        active_wan = self.determine_active_wan()
        if active_wan:
            self.snmp_data['🎯 ACTIVE WAN INTERFACE'] = active_wan
            # Insert Active WAN first
            tree.insert('', 'end', text='🎯 ACTIVE WAN INTERFACE', values=(active_wan,))
        
        # Insert WAN Change History
        if self.wan_change_history:
            tree.insert('', 'end', text='', values=('',))  # Empty separator
            history_header = tree.insert('', 'end', text='📜 WAN CHANGE HISTORY (Last 6)', values=('',))
            
            # Show history in reverse order (most recent first)
            for i, change in enumerate(reversed(self.wan_change_history)):
                full_timestamp = change['timestamp']  # Full timestamp: "2025-08-15 14:30:25"
                
                # Create a more compact display with full timestamp
                display_text = f"   {full_timestamp} - {change['description']}"
                
                # Add some visual indicators for different types of changes
                if "restored" in change['description'].lower():
                    display_text = f"   🟢 {full_timestamp} - {change['description']}"
                elif "lost" in change['description'].lower():
                    display_text = f"   🔴 {full_timestamp} - {change['description']}"
                elif "switched" in change['description'].lower():
                    display_text = f"   🔄 {full_timestamp} - {change['description']}"
                
                tree.insert(history_header, 'end', text=display_text, values=('',))
        else:
            tree.insert('', 'end', text='', values=('',))  # Empty separator
            tree.insert('', 'end', text='📜 WAN CHANGE HISTORY', values=('No changes recorded yet',))
            
        # Insert other data
        tree.insert('', 'end', text='', values=('',))  # Empty separator
        for name, value in self.snmp_data.items():
            if name != '🎯 ACTIVE WAN INTERFACE':  # Don't duplicate
                tree.insert('', 'end', text=name, values=(value,))
        
        # Update status label with current time
        if status_label:
            current_time = datetime.datetime.now().strftime("%H:%M:%S")
            status_label.config(text=f"Last updated: {current_time}")
    
    def refresh_data(self, tree):
        """Legacy refresh method for backwards compatibility"""
        self.refresh_status_display(tree)
    
    def show_config_window(self):
        """Show configuration window"""
        def create_config_window():
            root = tk.Tk()
            root.title("TP-Link ER605 SNMP Configuration")
            root.geometry("500x400")
            root.protocol("WM_DELETE_WINDOW", root.destroy)
            root.resizable(True, True)
            
            # Create main frame
            main_frame = ttk.Frame(root, padding="10")
            main_frame.pack(fill=tk.BOTH, expand=True)
            
            # Router IP
            ttk.Label(main_frame, text="Router IP:").pack(pady=(0,5), anchor='w')
            ip_var = tk.StringVar(value=self.config['router_ip'])
            ip_entry = ttk.Entry(main_frame, textvariable=ip_var, width=40)
            ip_entry.pack(pady=(0,10), fill='x')
            ip_entry.focus()
            
            # Community String
            ttk.Label(main_frame, text="Community String:").pack(pady=(0,5), anchor='w')
            comm_var = tk.StringVar(value=self.config['community'])
            comm_entry = ttk.Entry(main_frame, textvariable=comm_var, width=40)
            comm_entry.pack(pady=(0,10), fill='x')
            
            # Port
            ttk.Label(main_frame, text="SNMP Port:").pack(pady=(0,5), anchor='w')
            port_var = tk.StringVar(value=str(self.config['port']))
            port_entry = ttk.Entry(main_frame, textvariable=port_var, width=40)
            port_entry.pack(pady=(0,10), fill='x')
            
            # Refresh Interval
            ttk.Label(main_frame, text="Refresh Interval (seconds):").pack(pady=(0,5), anchor='w')
            interval_var = tk.StringVar(value=str(self.config['refresh_interval']))
            interval_entry = ttk.Entry(main_frame, textvariable=interval_var, width=40)
            interval_entry.pack(pady=(0,20), fill='x')
            
            def save_config():
                try:
                    self.config['router_ip'] = ip_var.get().strip()
                    self.config['community'] = comm_var.get().strip()
                    self.config['port'] = int(port_var.get().strip())
                    self.config['refresh_interval'] = int(interval_var.get().strip())
                    self.save_config()
                    messagebox.showinfo("Success", "Configuration saved!")
                    root.destroy()
                except ValueError as e:
                    messagebox.showerror("Error", "Please enter valid numeric values for port and interval.")
                except Exception as e:
                    messagebox.showerror("Error", f"Error saving configuration: {str(e)}")
            
            def cancel_config():
                root.destroy()
            
            # Button frame
            button_frame = ttk.Frame(main_frame)
            button_frame.pack(pady=10, fill='x')
            
            ttk.Button(button_frame, text="Save", command=save_config).pack(side='left', padx=(0,10))
            ttk.Button(button_frame, text="Cancel", command=cancel_config).pack(side='left')
            
            # Bind Enter key to save
            root.bind('<Return>', lambda e: save_config())
            root.bind('<Escape>', lambda e: cancel_config())
            
            root.mainloop()
        
        # Run in separate thread to avoid blocking
        threading.Thread(target=create_config_window, daemon=True).start()
    
    def start_monitoring(self):
        """Start SNMP monitoring"""
        if not self.monitoring:
            self.logger.info("Starting SNMP monitoring")
            self.monitoring = True
            self.monitor_thread = threading.Thread(target=self.monitor_snmp, daemon=True)
            self.monitor_thread.start()
            self.logger.info("SNMP monitoring thread started")
        else:
            self.logger.warning("Monitoring already active, ignoring start request")
    
    def stop_monitoring(self):
        """Stop SNMP monitoring"""
        if self.monitoring:
            self.logger.info("Stopping SNMP monitoring")
            self.monitoring = False
            self.logger.info("SNMP monitoring stopped")
        else:
            self.logger.debug("Monitoring already stopped")
    
    def test_connection_menu(self, icon, item):
        """Test connection from menu"""
        self.logger.info("Manual connection test requested")
        connectivity_result = self.test_connectivity()
        self.logger.info(f"Manual connectivity test result: {connectivity_result}")
        
        # Also test a basic SNMP query
        test_result = self.snmp_get('1.3.6.1.2.1.1.5.0')  # sysName
        self.logger.info(f"SNMP test result: {test_result}")
    
    def test_notification_menu(self, icon, item):
        """Test Windows notification from menu"""
        self.logger.info("Testing Windows notification system")
        
        # Test all notification methods directly without popup fallback
        test_title = "Test Notification"
        test_message = "This is a test of the Windows notification system"
        notification_sent = False
        
        # Method 1: Try plyer (cross-platform)
        if not notification_sent and PLYER_AVAILABLE:
            self.logger.info("Testing plyer notification...")
            try:
                notification.notify(
                    title=test_title,
                    message=test_message,
                    app_name="TP-Link ER605 Monitor",
                    timeout=10
                )
                notification_sent = True
                self.logger.info("SUCCESS: Test notification sent via plyer")
            except Exception as e:
                self.logger.warning(f"Plyer test notification failed: {str(e)}")
        
        # Method 2: Try win10toast (Windows-specific)
        if not notification_sent and TOAST_AVAILABLE and toaster:
            self.logger.info("Testing win10toast notification...")
            try:
                toaster.show_toast(
                    title=test_title,
                    msg=test_message,
                    duration=10,
                    threaded=True
                )
                notification_sent = True
                self.logger.info("SUCCESS: Test notification sent via win10toast")
            except Exception as e:
                self.logger.warning(f"Win10toast test notification failed: {str(e)}")
        
        # Method 3: Try PowerShell (with enhanced persistence)
        if not notification_sent:
            self.logger.info("Testing PowerShell notification...")
            try:
                ps_script = f'''
                Add-Type -AssemblyName System.Runtime.WindowsRuntime
                [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
                [Windows.UI.Notifications.ToastNotification, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
                [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
                
                $template = @"
                <toast duration="long">
                    <visual>
                        <binding template="ToastGeneric">
                            <text>{test_title}</text>
                            <text>{test_message}</text>
                        </binding>
                    </visual>
                    <actions>
                        <action activationType="system" arguments="dismiss" content="Dismiss"/>
                    </actions>
                </toast>
"@
                
                $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
                $xml.LoadXml($template)
                $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
                $toast.Tag = "TEST_NOTIFICATION_$(Get-Date -Format 'yyyyMMddHHmmss')"
                $toast.Group = "WAN_MONITORING"
                [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("TP-Link ER605 Monitor").Show($toast)
                '''
                
                result = subprocess.run(
                    ["powershell", "-Command", ps_script],
                    capture_output=True,
                    text=True,
                    timeout=15
                )
                
                if result.returncode == 0:
                    notification_sent = True
                    self.logger.info("SUCCESS: Test notification sent via PowerShell")
                else:
                    self.logger.warning(f"PowerShell test notification failed: {result.stderr}")
                    
            except Exception as e:
                self.logger.warning(f"PowerShell test notification failed: {str(e)}")
        
        # Final result
        if notification_sent:
            self.logger.info("Test notification completed successfully")
        else:
            self.logger.error("All Windows notification methods failed - check Windows notification settings")
            # Only show popup as a last resort with explanation
            def show_error_popup():
                try:
                    root = tk.Tk()
                    root.withdraw()  # Hide main window
                    messagebox.showinfo("Notification Test Failed", 
                                       "All Windows notification methods failed.\n\n"
                                       "Please check:\n"
                                       "- Windows notification settings\n"
                                       "- Focus Assist mode\n"
                                       "- Application notification permissions\n\n"
                                       "Check the log file for detailed error information.")
                    root.destroy()
                except:
                    pass
            
            # Run in thread to avoid blocking
            threading.Thread(target=show_error_popup, daemon=True).start()
    
    def quit_app(self, icon, item):
        """Quit the application"""
        self.stop_monitoring()
        icon.stop()
    
    def create_menu(self):
        """Create system tray context menu for ER605"""
        return pystray.Menu(
            pystray.MenuItem("ER605 Router Status", self.show_status_window),
            pystray.MenuItem("Configuration", self.show_config_window),
            pystray.MenuItem("---", None),  # Separator
            pystray.MenuItem("Start Monitoring", self.start_monitoring),
            pystray.MenuItem("Stop Monitoring", self.stop_monitoring),
            pystray.MenuItem("Test Connection", self.test_connection_menu),
            pystray.MenuItem("Test Notification", self.test_notification_menu),
            pystray.MenuItem("---", None),  # Separator
            pystray.MenuItem("Quit", self.quit_app)
        )
    
    def run(self):
        """Run the system tray application"""
        self.logger.info("Starting SNMP Tray Application")
        self.logger.info(f"Configuration loaded: {self.config}")
        
        try:
            # Test initial connectivity
            self.logger.info("Testing initial connectivity...")
            connectivity_result = self.test_connectivity()
            self.logger.info(f"Initial connectivity test: {connectivity_result}")
            
            icon_image = self.create_icon_image()
            icon = pystray.Icon("TP-Link ER605 Monitor", icon_image, menu=self.create_menu())
            
            # Start monitoring by default
            self.start_monitoring()
            
            self.logger.info("System tray icon created, entering main loop")
            # Run the system tray icon
            icon.run()
            
        except Exception as e:
            self.logger.error(f"Fatal error in application startup: {str(e)}")
            self.logger.exception("Full startup exception details:")
            raise

if __name__ == "__main__":
    app = SNMPTrayApp()
    app.run()
