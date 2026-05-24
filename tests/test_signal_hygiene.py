
import time
import pytest
from coherence.core.sentinel import (
    CoherenceSentinel,
    SystemMetrics,
    CONFIG,
    calculate_amplification_ratio,
)

def test_blindness_veto():
    """
    Verifies that the Sentinel declares 'STALE' status ('Signal Lost')
    when data is older than max_signal_lag_seconds.
    """
    sentinel = CoherenceSentinel()
    
    # 1. Ingest stale data (400s lag > 300s limit)
    now = time.time()
    stale_ts = now - 400
    
    metric = SystemMetrics(
        timestamp=stale_ts,
        cpu_percent=50.0,
        memory_used_mb=1024.0,
        net_sent_packets=1000,
        net_recv_packets=1000
    )
    
    sentinel.ingest(metric)
    
    # Fill history to avoid WARMUP (need 5 points)
    for _ in range(4):
        sentinel.ingest(metric)
        
    analysis = sentinel.analyze()
    
    # 2. Verify Status
    assert analysis["status"] == "STALE"
    assert "signal_lag" in analysis["metrics"]
    assert analysis["metrics"]["signal_lag"] >= 400
    assert analysis["veto"] is None
    
    print("\n[PASS] Blindness Veto verified: STALE status triggered by lag.")

def test_fresh_signal():
    """
    Verifies that fresh data is processed normally.
    """
    sentinel = CoherenceSentinel()
    now = time.time()
    
    metric = SystemMetrics(
        timestamp=now,
        cpu_percent=10.0, # Low CPU -> STABLE
        memory_used_mb=1024.0,
        net_sent_packets=1000,
        net_recv_packets=1000
    )
    
    for _ in range(5):
        sentinel.ingest(metric)
        
    analysis = sentinel.analyze()
    
    assert analysis["status"] == "STABLE"
    assert analysis["metrics"]["signal_lag"] < 1.0


def test_sent_only_network_delta_triggers_amplification_veto():
    """
    Egress growth with no matching ingress is retry/fan-out amplification,
    not a nominal 1:1 ratio.
    """
    sentinel = CoherenceSentinel()
    now = time.time()

    for i in range(5):
        sentinel.ingest(
            SystemMetrics(
                timestamp=now + i,
                cpu_percent=10.0,
                memory_used_mb=1024.0,
                net_sent_packets=1000 + (i * 100),
                net_recv_packets=1000,
            )
        )

    analysis = sentinel.analyze()

    assert analysis["status"] == "UNSTABLE"
    assert analysis["veto"]["type"] == "INTENT"
    assert analysis["metrics"]["amp_ratio"] == float("inf")


def test_amplification_ratio_handles_counter_resets():
    assert calculate_amplification_ratio(sent_delta=-10, recv_delta=100) == 0.0
    assert calculate_amplification_ratio(sent_delta=0, recv_delta=0) == 1.0
    assert calculate_amplification_ratio(sent_delta=100, recv_delta=0) == float("inf")
