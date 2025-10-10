#!/usr/bin/env python3
"""
Start script for THEO CLOTHING INVENTORY SYSTEM
"""

import os
import sys
import socket
from app import app

def get_local_ip():
    """Get the local IP address - fixed to 192.168.68.103"""
    return "192.168.68.103"

def main():
    print("=" * 60)
    print("    THEO CLOTHING INVENTORY SYSTEM")
    print("=" * 60)
    print()
    
    local_ip = get_local_ip()
    
    print("🚀 Starting the application...")
    print()
    print("📍 Access URLs:")
    print(f"   Local:  http://localhost:5001")
    print(f"   Network: http://{local_ip}:5001")
    print()
    print("⚠️  Important Notes:")
    print("   - Firebase is configured and ready for production use")
    print("   - All data is stored in Firebase Cloud")
    print()
    print("🛑 Press Ctrl+C to stop the server")
    print("=" * 60)
    print()
    
    try:
        app.run(host='0.0.0.0', port=5001, debug=True)
    except KeyboardInterrupt:
        print("\n👋 Server stopped. Goodbye!")
    except Exception as e:
        print(f"\n❌ Error starting server: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
