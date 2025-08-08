from flask import Flask, render_template, jsonify, request
import json
import threading
import time

app = Flask(__name__)

# Global data storage
flow_stats = {}
packet_stats = {}
switch_info = {}

@app.route('/')
def index():
    return render_template('dashboard.html')

@app.route('/api/flow_stats', methods=['POST'])
def receive_flow_stats():
    global flow_stats
    data = request.json
    if data:
        # Group by switch
        for flow in data:
            dpid = flow['dpid']
            if dpid not in flow_stats:
                flow_stats[dpid] = []
            flow_stats[dpid].append(flow)
    return jsonify({"status": "success"})

@app.route('/api/packet_stats', methods=['POST'])
def receive_packet_stats():
    global packet_stats
    data = request.json
    if data:
        packet_stats.update(data)
    return jsonify({"status": "success"})

@app.route('/api/stats')
def get_stats():
    return jsonify({
        "flow_stats": flow_stats,
        "packet_stats": packet_stats,
        "switch_info": switch_info
    })

@app.route('/api/clear_stats')
def clear_stats():
    global flow_stats, packet_stats
    flow_stats = {}
    packet_stats = {}
    return jsonify({"status": "cleared"})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True) 