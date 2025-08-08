from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import MAIN_DISPATCHER, DEAD_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3
from ryu.lib import hub
from ryu.lib.packet import packet, ethernet, arp, ipv4, icmp
import requests
import json
import time

class TrafficMonitor(app_manager.RyuApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super(TrafficMonitor, self).__init__(*args, **kwargs)
        self.mac_to_port = {}
        self.datapaths = {}
        self.flow_stats = {}
        self.packet_stats = {}
        self.monitor_thread = hub.spawn(self._monitor)

    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            self.logger.info(f"Switch {datapath.id} connected")
            self.datapaths[datapath.id] = datapath
            self._install_table_miss_flow(datapath)
        elif ev.state == DEAD_DISPATCHER:
            self.logger.info(f"Switch {datapath.id} disconnected")
            self.datapaths.pop(datapath.id, None)

    def _install_table_miss_flow(self, datapath):
        """Install table-miss flow entry"""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        
        match = parser.OFPMatch()
        actions = [parser.OFPActionOutput(ofproto.OFPP_CONTROLLER,
                                          ofproto.OFPCML_NO_BUFFER)]
        self.add_flow(datapath, 0, match, actions)
        self.logger.info(f"Table-miss flow installed on switch {datapath.id}")

    def add_flow(self, datapath, priority, match, actions, buffer_id=None):
        """Add flow entry to switch"""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        
        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS, actions)]
        
        if buffer_id:
            mod = parser.OFPFlowMod(datapath=datapath, buffer_id=buffer_id,
                                    priority=priority, match=match, instructions=inst)
        else:
            mod = parser.OFPFlowMod(datapath=datapath, priority=priority,
                                    match=match, instructions=inst)
        
        datapath.send_msg(mod)

    def _monitor(self):
        """Monitor thread - request stats every 5 seconds"""
        while True:
            for dp in list(self.datapaths.values()):
                self._request_stats(dp)
            hub.sleep(5)

    def _request_stats(self, datapath):
        """Request flow statistics from switch"""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        
        req = parser.OFPFlowStatsRequest(datapath)
        datapath.send_msg(req)

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, MAIN_DISPATCHER)
    def switch_features_handler(self, ev):
        datapath = ev.msg.datapath
        self.logger.info(f"Switch {datapath.id} features received")
        self._install_table_miss_flow(datapath)

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match['in_port']

        # Quick IPv6 filter - drop IPv6 packets silently
        try:
            pkt = packet.Packet(msg.data)
            eth = pkt.get_protocols(ethernet.ethernet)[0]
            
            # Check if this is an IPv6 packet (ethertype 0x86dd)
            if eth.ethertype == 0x86dd:
                # Silently drop IPv6 packets
                return
        except:
            pass

        # Parse packet (IPv4 only now)
        try:
            pkt = packet.Packet(msg.data)
            eth = pkt.get_protocols(ethernet.ethernet)[0]
            arp_pkt = pkt.get_protocols(arp.arp)
            ip_pkt = pkt.get_protocols(ipv4.ipv4)
            icmp_pkt = pkt.get_protocols(icmp.icmp)
        except:
            return

        dst = eth.dst
        src = eth.src
        dpid = datapath.id
        self.mac_to_port.setdefault(dpid, {})

        # Learn MAC address
        self.mac_to_port[dpid][src] = in_port

        # Determine packet type (IPv4 only)
        packet_type = "Unknown"
        if arp_pkt:
            packet_type = f"ARP({arp_pkt[0].opcode})"
        elif ip_pkt:
            if icmp_pkt:
                packet_type = f"ICMP({icmp_pkt[0].type})"
            else:
                packet_type = "IPv4"

        # Log packet
        self.logger.info(f"Switch {dpid}: {packet_type} {src} -> {dst} (port {in_port})")

        # Update packet statistics
        key = f"{dpid}_{packet_type}"
        self.packet_stats[key] = self.packet_stats.get(key, 0) + 1

        # Determine output port
        if dst in self.mac_to_port[dpid]:
            out_port = self.mac_to_port[dpid][dst]
        else:
            out_port = ofproto.OFPP_FLOOD

        actions = [parser.OFPActionOutput(out_port)]

        # Install flow for unicast traffic
        if out_port != ofproto.OFPP_FLOOD:
            match = parser.OFPMatch(in_port=in_port, eth_dst=dst, eth_src=src)
            self.add_flow(datapath, 1, match, actions)

        # Send packet out
        data = None
        if msg.buffer_id == ofproto.OFP_NO_BUFFER:
            data = msg.data

        out = parser.OFPPacketOut(datapath=datapath, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        datapath.send_msg(out)

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply_handler(self, ev):
        """Handle flow statistics reply"""
        body = ev.msg.body
        datapath = ev.msg.datapath
        dpid = datapath.id

        self.logger.info(f"\n=== Flow Statistics for Switch {dpid} ===")
        flow_data = []

        for stat in body:
            # Extract flow information
            in_port = stat.match.get('in_port', -1)
            out_ports = []
            
            if stat.instructions:
                for inst in stat.instructions:
                    if inst.type == datapath.ofproto.OFPIT_APPLY_ACTIONS:
                        for action in inst.actions:
                            if hasattr(action, 'port'):
                                out_ports.append(action.port)

            # Create flow entry
            flow_entry = {
                "dpid": dpid,
                "in_port": in_port,
                "out_ports": out_ports,
                "packets": stat.packet_count,
                "bytes": stat.byte_count,
                "priority": stat.priority,
                "duration": stat.duration_sec,
                "idle_timeout": stat.idle_timeout,
                "hard_timeout": stat.hard_timeout
            }
            flow_data.append(flow_entry)

            # Log flow details
            self.logger.info(f"Flow: In={in_port}, Out={out_ports}, "
                             f"Packets={stat.packet_count}, Bytes={stat.byte_count}, "
                             f"Priority={stat.priority}")

        # Store flow statistics
        self.flow_stats[dpid] = flow_data

        # Send to web dashboard
        try:
            requests.post("http://localhost:5000/api/flow_stats", 
                         json=flow_data, timeout=2)
        except Exception as e:
            self.logger.warning(f"Failed to send to dashboard: {e}")

        # Send packet statistics
        try:
            requests.post("http://localhost:5000/api/packet_stats", 
                         json=self.packet_stats, timeout=2)
        except Exception as e:
            self.logger.warning(f"Failed to send packet stats: {e}") 