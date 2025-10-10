#!/usr/bin/env python3
"""
Production version of THEO CLOTHING INVENTORY SYSTEM
Optimized for Render deployment
"""

import os
from app import app

def main():
    # Production settings
    port = int(os.environ.get('PORT', 5001))
    debug = os.environ.get('DEBUG', 'False').lower() == 'true'
    
    print("=" * 60)
    print("    THEO CLOTHING INVENTORY SYSTEM")
    print("    🚀 PRODUCTION MODE")
    print("=" * 60)
    print(f"📍 Port: {port}")
    print(f"🔧 Debug: {debug}")
    print("=" * 60)
    
    try:
        # Use gunicorn for production
        if os.environ.get('RENDER'):
            # Running on Render - use gunicorn
            import gunicorn.app.wsgiapp as wsgi
            wsgi.run()
        else:
            # Local development
            app.run(host='0.0.0.0', port=port, debug=debug)
    except Exception as e:
        print(f"❌ Error starting server: {e}")

if __name__ == "__main__":
    main()
