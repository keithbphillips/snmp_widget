#!/usr/bin/env python3

import subprocess
import sys

def run_snmp_command(oid):
    """Run snmpget command and return result"""
    try:
        cmd = f'snmpget -v2c -c public 192.168.68.1:161 {oid}'
        result = subprocess.run(cmd, capture_output=True, text=True, shell=True, timeout=10)
        if result.returncode == 0:
            return result.stdout.strip()
        else:
            return f"ERROR: {result.stderr.strip()}"
    except Exception as e:
        return f"EXCEPTION: {str(e)}"

def run_snmpwalk_command(base_oid):
    """Run snmpwalk command and return results"""
    try:
        cmd = f'snmpwalk -v2c -c public 192.168.68.1:161 {base_oid}'
        result = subprocess.run(cmd, capture_output=True, text=True, shell=True, timeout=15)
        if result.returncode == 0:
            return result.stdout.strip().split('\n')
        else:
            return [f"ERROR: {result.stderr.strip()}"]
    except Exception as e:
        return [f"EXCEPTION: {str(e)}"]

def extract_interface_index(line):
    """Extract interface index from SNMP response line"""
    try:
        if '.' in line and '=' in line:
            oid_part = line.split('=')[0].strip()
            index = oid_part.split('.')[-1]
            return int(index)
    except:
        pass
    return None

def main():
    print("=== COMPLETE INTERFACE DIAGNOSTIC ===")
    print("Testing ALL interfaces with WAN1 DISCONNECTED")
    print()
    
    # Get all interface descriptions
    print("=== ALL INTERFACE DESCRIPTIONS ===")
    if_desc_lines = run_snmpwalk_command("1.3.6.1.2.1.2.2.1.2")
    interfaces = {}
    
    for line in if_desc_lines:
        if 'ifDescr' in line and '=' in line:
            index = extract_interface_index(line)
            if index:
                desc = line.split('=')[1].strip()
                interfaces[index] = {'desc': desc}
                print(f"Interface {index}: {desc}")
    
    print()
    
    # Get operational status for all interfaces
    print("=== ALL INTERFACE OPERATIONAL STATUS ===")
    oper_lines = run_snmpwalk_command("1.3.6.1.2.1.2.2.1.8")
    
    for line in oper_lines:
        if 'ifOperStatus' in line and '=' in line:
            index = extract_interface_index(line)
            if index and index in interfaces:
                status = line.split('=')[1].strip()
                interfaces[index]['oper_status'] = status
                print(f"Interface {index}: {status}")
    
    print()
    
    # Get administrative status for all interfaces
    print("=== ALL INTERFACE ADMINISTRATIVE STATUS ===")
    admin_lines = run_snmpwalk_command("1.3.6.1.2.1.2.2.1.7")
    
    for line in admin_lines:
        if 'ifAdminStatus' in line and '=' in line:
            index = extract_interface_index(line)
            if index and index in interfaces:
                status = line.split('=')[1].strip()
                interfaces[index]['admin_status'] = status
                print(f"Interface {index}: {status}")
    
    print()
    
    # Get traffic counters for all interfaces
    print("=== ALL INTERFACE TRAFFIC (ifOutOctets) ===")
    traffic_lines = run_snmpwalk_command("1.3.6.1.2.1.2.2.1.16")
    
    for line in traffic_lines:
        if 'ifOutOctets' in line and '=' in line:
            index = extract_interface_index(line)
            if index and index in interfaces:
                traffic = line.split('=')[1].strip()
                interfaces[index]['out_traffic'] = traffic
                
                # Try to extract numeric value for sorting
                try:
                    numeric_traffic = int(''.join(filter(str.isdigit, traffic)))
                    interfaces[index]['out_traffic_num'] = numeric_traffic
                except:
                    interfaces[index]['out_traffic_num'] = 0
                
                print(f"Interface {index}: {traffic}")
    
    print()
    
    # Get last change times
    print("=== ALL INTERFACE LAST CHANGE TIMES ===")
    change_lines = run_snmpwalk_command("1.3.6.1.2.1.2.2.1.9")
    
    for line in change_lines:
        if 'ifLastChange' in line and '=' in line:
            index = extract_interface_index(line)
            if index and index in interfaces:
                change_time = line.split('=')[1].strip()
                interfaces[index]['last_change'] = change_time
                print(f"Interface {index}: {change_time}")
    
    print()
    
    # Analysis section
    print("=== COMPREHENSIVE ANALYSIS ===")
    print()
    
    # Focus on interfaces with significant traffic
    significant_interfaces = []
    for index, data in interfaces.items():
        traffic_num = data.get('out_traffic_num', 0)
        if traffic_num > 1000000:  # > 1MB
            significant_interfaces.append((index, traffic_num))
    
    # Sort by traffic volume
    significant_interfaces.sort(key=lambda x: x[1], reverse=True)
    
    print("INTERFACES WITH SIGNIFICANT TRAFFIC (>1MB):")
    for index, traffic_num in significant_interfaces:
        data = interfaces[index]
        desc = data.get('desc', 'Unknown')
        oper_status = data.get('oper_status', 'Unknown')
        traffic = data.get('out_traffic', 'Unknown')
        
        # Parse status
        if 'up(1)' in oper_status.lower() or 'integer: 1' in oper_status.lower():
            status_simple = "UP"
        elif 'down(2)' in oper_status.lower() or 'integer: 2' in oper_status.lower():
            status_simple = "DOWN"
        else:
            status_simple = "UNKNOWN"
        
        print(f"  Interface {index}: {desc}")
        print(f"    Status: {status_simple}")
        print(f"    Traffic: {traffic_num/1000000:.1f} MB")
        print()
    
    # Look for interfaces that changed recently
    print("INTERFACES WITH STATUS CHANGES:")
    changed_interfaces = []
    for index, data in interfaces.items():
        last_change = data.get('last_change', '')
        if last_change and '0:00:00.00' not in last_change:
            changed_interfaces.append((index, data))
    
    if changed_interfaces:
        for index, data in changed_interfaces:
            desc = data.get('desc', 'Unknown')
            change_time = data.get('last_change', 'Unknown')
            print(f"  Interface {index}: {desc} - Changed at: {change_time}")
    else:
        print("  No recent interface changes detected")
    
    print()
    
    # Final conclusions
    print("=== CONCLUSIONS ===")
    if len(significant_interfaces) >= 2:
        primary_idx, primary_traffic = significant_interfaces[0]
        secondary_idx, secondary_traffic = significant_interfaces[1]
        
        primary_data = interfaces[primary_idx]
        secondary_data = interfaces[secondary_idx]
        
        print(f"PRIMARY WAN CANDIDATE: Interface {primary_idx}")
        print(f"  Description: {primary_data.get('desc', 'Unknown')}")
        print(f"  Traffic: {primary_traffic/1000000:.1f} MB")
        print()
        
        print(f"SECONDARY WAN CANDIDATE: Interface {secondary_idx}")
        print(f"  Description: {secondary_data.get('desc', 'Unknown')}")
        print(f"  Traffic: {secondary_traffic/1000000:.1f} MB")
        print()
        
        # Check if either is down
        primary_status = primary_data.get('oper_status', '')
        secondary_status = secondary_data.get('oper_status', '')
        
        if 'down' in primary_status.lower() and 'up' in secondary_status.lower():
            print(f"DETECTED: Interface {primary_idx} appears to be the DISCONNECTED port")
            print(f"DETECTED: Interface {secondary_idx} appears to be the ACTIVE port")
        elif 'down' in secondary_status.lower() and 'up' in primary_status.lower():
            print(f"DETECTED: Interface {secondary_idx} appears to be the DISCONNECTED port")
            print(f"DETECTED: Interface {primary_idx} appears to be the ACTIVE port")
        else:
            print("STATUS DETECTION: Unable to determine disconnected port via status")
            print("TRAFFIC ANALYSIS: Interface with higher traffic is likely the active WAN")

if __name__ == "__main__":
    main()