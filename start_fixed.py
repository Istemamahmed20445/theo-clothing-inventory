#!/usr/bin/env python3
"""
Fixed start script for THEO CLOTHING INVENTORY SYSTEM
Always starts on 192.168.68.54:5001
"""

import os
import sys
from app import app

def main():
    print("=" * 60)
    print("    THEO CLOTHING INVENTORY SYSTEM")
    print("=" * 60)
    print()
    
    print("🚀 Starting the application...")
    print()
    print("📍 Access URLs:")
    print("   Local:  http://localhost:8000")
    print("   Network: http://192.168.68.103:8000")
    print()
    print("⚠️  Important Notes:")
    print("   - Firebase is configured and ready for production use")
    print("   - All data is stored in Firebase Cloud")
    print("   - Fixed IP: 192.168.68.103:8000")
    print()
    print("🛑 Press Ctrl+C to stop the server")
    print("=" * 60)
    print()
    
    try:
            app.run(host='192.168.68.103', port=8000, debug=True)
    except KeyboardInterrupt:
        print("\n👋 Server stopped. Goodbye!")
    except Exception as e:
        print(f"\n❌ Error starting server: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
