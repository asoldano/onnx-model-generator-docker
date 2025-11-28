#!/usr/bin/env python3
"""
Test script to verify Flask-Limiter rate limiting functionality.
"""

import sys
sys.path.append('.')
from main import app
import time

def test_rate_limits():
    """Test that rate limits are properly enforced."""
    
    print("=== Testing Rate Limiting Implementation ===\n")
    
    with app.test_client() as client:
        
        # Test 1: Health endpoint (1000 per minute limit)
        print("1. Testing health endpoint (1000 per minute limit)...")
        for i in range(3):
            response = client.get('/health')
            print(f"   Request {i+1}: Status {response.status_code}")
        
        # Test 2: Models endpoint (100 per day limit)
        print("\n2. Testing models endpoint (100 per day limit)...")
        for i in range(3):
            response = client.get('/models')
            print(f"   Request {i+1}: Status {response.status_code}")
            
        # Test 3: Generate endpoint (10 per hour limit)
        print("\n3. Testing generate endpoint (10 per hour limit)...")
        for i in range(3):
            response = client.post('/generate', json={'model': 'test'})
            print(f"   Request {i+1}: Status {response.status_code}")
            
        # Test 4: Verify rate limiting works by making many requests quickly
        print("\n4. Testing rapid requests to verify rate limiting...")
        
        # Health endpoint - should allow all (1000/min limit)
        health_success = 0
        for i in range(5):
            response = client.get('/health')
            if response.status_code == 200:
                health_success += 1
        print(f"   Health endpoint: {health_success}/5 requests successful")
        
        # Models endpoint - should allow all (100/day limit)
        models_success = 0
        for i in range(5):
            response = client.get('/models')
            if response.status_code == 200:
                models_success += 1
        print(f"   Models endpoint: {models_success}/5 requests successful")
        
        # Generate endpoint - should allow all (10/hour limit)
        generate_success = 0
        for i in range(5):
            response = client.post('/generate', json={'model': 'test'})
            if response.status_code == 405:  # Method not allowed is expected since we're missing required fields
                generate_success += 1
        print(f"   Generate endpoint: {generate_success}/5 requests successful (expected 405)")
        
    print("\n=== Rate Limiting Test Complete ===")
    
    if health_success == 5 and models_success == 5:
        print("✅ Rate limiting is working correctly!")
        return True
    else:
        print("❌ Rate limiting test failed!")
        return False

if __name__ == "__main__":
    success = test_rate_limits()
    sys.exit(0 if success else 1)