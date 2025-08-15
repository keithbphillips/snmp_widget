from pysnmp.hlapi import (
    SnmpEngine,
    CommunityData,
    UdpTransportTarget,
    ContextData,
    ObjectType,
    ObjectIdentity,
    getCmd
)
import time

# Configuration
ROUTER_IP = "192.168.68.1"    # Change to your router’s SNMP IP
COMMUNITY = "public"          # Change to your SNMP community
POLL_INTERVAL = 10            # Seconds between checks

# OIDs
OID_DEFAULT_ROUTE  = "1.3.6.1.2.1.4.21.1.7.0.0.0.0"  # ipRouteNextHop.0.0.0.0
OID_ROUTE_IFINDEX = "1.3.6.1.2.1.4.21.1.2.0.0.0.0"  # ipRouteIfIndex.0.0.0.0

# WAN interface indices (from your SNMP walk)
WAN1_IFINDEX = 1026  # eth0
WAN2_IFINDEX = 1027  # eth1

# Traffic counters
WAN1_IN  = f"1.3.6.1.2.1.2.2.1.10.{WAN1_IFINDEX}"  # ifInOctets
WAN1_OUT = f"1.3.6.1.2.1.2.2.1.16.{WAN1_IFINDEX}"  # ifOutOctets
WAN2_IN  = f"1.3.6.1.2.1.2.2.1.10.{WAN2_IFINDEX}"
WAN2_OUT = f"1.3.6.1.2.1.2.2.1.16.{WAN2_IFINDEX}"

def snmp_get(oid):
    iterator = getCmd(
        SnmpEngine(),
        CommunityData(COMMUNITY, mpModel=1),
        UdpTransportTarget((ROUTER_IP, 161), timeout=2, retries=1),
        ContextData(),
        ObjectType(ObjectIdentity(oid))
    )
    errorIndication, errorStatus, errorIndex, varBinds = next(iterator)
    if errorIndication or errorStatus:
        return None
    for varBind in varBinds:
        return str(varBind[1])
    return None

def main():
    print("Monitoring WAN status... (Ctrl+C to stop)")
    while True:
        default_gateway = snmp_get(OID_DEFAULT_ROUTE)
        route_ifindex   = snmp_get(OID_ROUTE_IFINDEX)

        wan1_in  = snmp_get(WAN1_IN)
        wan1_out = snmp_get(WAN1_OUT)
        wan2_in  = snmp_get(WAN2_IN)
        wan2_out = snmp_get(WAN2_OUT)

        print("\n--- WAN Status ---")
        print(f"Default route → {default_gateway} (ifIndex {route_ifindex})")
        print(f"WAN1 (eth0, ifIndex {WAN1_IFINDEX}): in={wan1_in}, out={wan1_out}")
        print(f"WAN2 (eth1, ifIndex {WAN2_IFINDEX}): in={wan2_in}, out={wan2_out}")

        if route_ifindex:
            if str(route_ifindex) == str(WAN1_IFINDEX):
                print("→ WAN1 is ACTIVE")
            elif str(route_ifindex) == str(WAN2_IFINDEX):
                print("→ WAN2 is ACTIVE")
            else:
                print("→ Default route on unknown interface index!")
        else:
            print("→ Could not determine active WAN.")

        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
