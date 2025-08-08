from mininet.topo import Topo
from mininet.net import Mininet
from mininet.node import RemoteController
from mininet.cli import CLI
from mininet.log import setLogLevel

class SimpleTopo(Topo):
    def build(self):
        # Create switches
        s1 = self.addSwitch('s1')
        s2 = self.addSwitch('s2')
        
        # Create hosts
        h1 = self.addHost('h1', ip='10.0.0.1/24')
        h2 = self.addHost('h2', ip='10.0.0.2/24')
        h3 = self.addHost('h3', ip='10.0.0.3/24')
        h4 = self.addHost('h4', ip='10.0.0.4/24')
        
        # Connect hosts to switches
        self.addLink(h1, s1)
        self.addLink(h2, s1)
        self.addLink(h3, s2)
        self.addLink(h4, s2)
        
        # Connect switches
        self.addLink(s1, s2)

def configure_network(net):
    """Configure network settings"""
    for host in net.hosts:
        # Disable IPv6
        host.cmd('sysctl -w net.ipv6.conf.all.disable_ipv6=1')
        host.cmd('sysctl -w net.ipv6.conf.default.disable_ipv6=1')
        host.cmd('sysctl -w net.ipv6.conf.lo.disable_ipv6=1')
        
        # Clear any default routes
        host.cmd('ip route del default 2>/dev/null || true')
        
        print(f"Configured {host.name}")

if __name__ == '__main__':
    setLogLevel('info')
    
    # Create controller
    c0 = RemoteController('c0', ip='127.0.0.1', port=6633)
    
    # Create network
    net = Mininet(topo=SimpleTopo(), controller=c0)
    net.start()
    
    # Configure network
    configure_network(net)
    
    print("=== SDN Traffic Monitoring Topology ===")
    print("Hosts: h1(10.0.0.1), h2(10.0.0.2), h3(10.0.0.3), h4(10.0.0.4)")
    print("Switches: s1, s2")
    print("Try: h1 ping h3, h2 ping h4, or iperf between hosts")
    
    CLI(net)
    net.stop() 