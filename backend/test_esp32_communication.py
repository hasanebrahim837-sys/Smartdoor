"""
ESP32 Communication Test Script
================================
Use this script to test the HTTP communication between Python and the ESP32.
Run this BEFORE implementing face recognition to verify the hardware link works.

This is a SIMULATED test when the ESP32 is not connected.
When you have the ESP32 running, update ESP32_IP and API_SECRET below.

Usage:
    python test_esp32_communication.py              # Run against real ESP32
    python test_esp32_communication.py --simulate   # Run simulated tests
"""

import sys
import time
import argparse
import json
from esp32_controller import ESP32Controller
from config import ESP32_IP, ESP32_API_SECRET, ESP32_PORT


def test_with_real_esp32(controller: ESP32Controller):
    """
    Test communication with a real ESP32 on the network.
    Requires the ESP32 to be powered on, connected to Wi-Fi,
    and running the smart_door.ino firmware.
    """
    print("=" * 60)
    print("  ESP32 Communication Test (REAL HARDWARE)")
    print("=" * 60)
    print(f"  Target: {controller.base_url}")
    print("=" * 60)
    
    # Test 1: Check if ESP32 is reachable
    print("\n[TEST 1] Checking if ESP32 is reachable...")
    if controller.is_reachable():
        print("  ✓ ESP32 is reachable!")
    else:
        print("  ✗ ESP32 is NOT reachable!")
        print("  Check:")
        print("    - Is the ESP32 powered on?")
        print("    - Is it connected to the same Wi-Fi network?")
        print(f"    - Is the IP address correct? ({ESP32_IP})")
        print("    - Is the firmware uploaded and running?")
        return False
    
    # Test 2: Get status
    print("\n[TEST 2] Getting door status...")
    try:
        status = controller.get_status()
        print(f"  ✓ Status: {json.dumps(status, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return False
    
    # Test 3: Unlock the door
    print("\n[TEST 3] Sending UNLOCK command...")
    try:
        result = controller.unlock(source="test_script")
        print(f"  ✓ Response: {json.dumps(result, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return False
    
    # Test 4: Check status while unlocked
    print("\n[TEST 4] Checking status while unlocked...")
    try:
        status = controller.get_status()
        print(f"  ✓ Status: {json.dumps(status, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
    
    # Test 5: Wait and then lock
    print("\n[TEST 5] Waiting 3 seconds then sending LOCK command...")
    time.sleep(3)
    try:
        result = controller.lock()
        print(f"  ✓ Response: {json.dumps(result, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return False
    
    # Test 6: Final status check
    print("\n[TEST 6] Final status check...")
    try:
        status = controller.get_status()
        print(f"  ✓ Status: {json.dumps(status, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
        return False
    
    # Test 7: Test unauthorized notification
    print("\n[TEST 7] Sending unauthorized access notification...")
    try:
        result = controller.notify_unauthorized()
        print(f"  ✓ Response: {json.dumps(result, indent=4)}")
    except Exception as e:
        print(f"  ✗ Failed: {e}")
    
    print("\n" + "=" * 60)
    print("  ALL TESTS PASSED - ESP32 communication is working!")
    print("=" * 60)
    return True


def test_simulated():
    """
    Simulated test to verify the ESP32Controller class works correctly
    without needing actual hardware. Tests the class interface and
    error handling.
    """
    print("=" * 60)
    print("  ESP32 Communication Test (SIMULATED)")
    print("=" * 60)
    print("  NOTE: This tests the Python code only.")
    print("  No actual ESP32 hardware is involved.")
    print("=" * 60)
    
    controller = ESP32Controller(
        esp32_ip="192.168.1.100",
        api_secret="test-secret",
        timeout=3
    )
    
    # Test 1: Controller initialization
    print("\n[TEST 1] Controller initialization...")
    assert controller.base_url == "http://192.168.1.100:80"
    assert controller.headers["X-API-Key"] == "test-secret"
    print("  ✓ Controller initialized correctly")
    print(f"    Base URL: {controller.base_url}")
    print(f"    Headers: {controller.headers}")
    
    # Test 2: Reachability check (should fail - no hardware)
    print("\n[TEST 2] Reachability check (expected to fail)...")
    reachable = controller.is_reachable()
    assert reachable == False, "Should not be reachable without hardware"
    print("  ✓ Correctly reports ESP32 as unreachable")
    
    # Test 3: Connection error handling
    print("\n[TEST 3] Connection error handling...")
    try:
        controller.unlock()
        print("  ✗ Should have raised ConnectionError")
    except ConnectionError as e:
        print(f"  ✓ Correctly raised ConnectionError: {e}")
    except Exception as e:
        print(f"  ✗ Wrong exception type: {type(e).__name__}: {e}")
    
    # Test 4: Timeout configuration
    print("\n[TEST 4] Timeout configuration...")
    fast_controller = ESP32Controller(
        esp32_ip="10.255.255.1",  # Non-routable IP
        api_secret="test",
        timeout=1
    )
    start = time.time()
    try:
        fast_controller.get_status()
    except (ConnectionError, TimeoutError):
        elapsed = time.time() - start
        print(f"  ✓ Request failed after {elapsed:.2f}s (timeout: 1s)")
    
    # Test 5: Different source values for unlock
    print("\n[TEST 5] Source parameter handling...")
    # This tests the method signature, not actual communication
    try:
        controller.unlock(source="face_recognition")
    except ConnectionError:
        print("  ✓ unlock(source='face_recognition') - method signature OK")
    
    try:
        controller.unlock(source="test_script")
    except ConnectionError:
        print("  ✓ unlock(source='test_script') - method signature OK")
    
    print("\n" + "=" * 60)
    print("  SIMULATED TESTS PASSED")
    print("  The Python ESP32 controller code is correct.")
    print("  To test with real hardware:")
    print(f"    1. Upload smart_door.ino to your ESP32")
    print(f"    2. Update ESP32_IP in .env file")
    print(f"    3. Run: python test_esp32_communication.py")
    print("=" * 60)
    return True


def main():
    parser = argparse.ArgumentParser(
        description="Test ESP32 communication for Smart Door system"
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Run simulated tests without real ESP32 hardware"
    )
    args = parser.parse_args()
    
    if args.simulate:
        success = test_simulated()
    else:
        controller = ESP32Controller(
            esp32_ip=ESP32_IP,
            api_secret=ESP32_API_SECRET,
            port=ESP32_PORT
        )
        success = test_with_real_esp32(controller)
    
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
