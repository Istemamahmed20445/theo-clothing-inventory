#!/usr/bin/env python3
"""
Setup script for THEO CLOTHING INVENTORY SYSTEM
This script helps with initial configuration and setup
"""

import os
import sys
import subprocess
import json
from pathlib import Path

def print_banner():
    print("=" * 60)
    print("    THEO CLOTHING INVENTORY SYSTEM SETUP")
    print("=" * 60)
    print()

def check_python_version():
    """Check if Python version is compatible"""
    if sys.version_info < (3, 7):
        print("❌ Python 3.7 or higher is required")
        print(f"Current version: {sys.version}")
        return False
    print(f"✅ Python version: {sys.version.split()[0]}")
    return True

def install_dependencies():
    """Install required Python packages"""
    print("📦 Installing dependencies...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
        print("✅ Dependencies installed successfully")
        return True
    except subprocess.CalledProcessError:
        print("❌ Failed to install dependencies")
        return False

def check_firebase_config():
    """Check if Firebase configuration exists"""
    firebase_file = Path("firebase-service-account.json")
    if not firebase_file.exists():
        print("❌ Firebase service account file not found")
        print("Please download your Firebase service account key and save it as 'firebase-service-account.json'")
        return False
    
    try:
        with open(firebase_file, 'r') as f:
            config = json.load(f)
            if config.get('project_id') == 'theo-clothing-inventory':
                print("⚠️  Using default Firebase configuration")
                print("Please replace with your actual Firebase service account key")
                return False
            else:
                print("✅ Firebase configuration found")
                return True
    except json.JSONDecodeError:
        print("❌ Invalid Firebase configuration file")
        return False

def create_directories():
    """Create necessary directories"""
    directories = [
        "static/uploads",
        "static/css",
        "static/js",
        "templates"
    ]
    
    for directory in directories:
        Path(directory).mkdir(parents=True, exist_ok=True)
    
    print("✅ Directories created")

def get_network_info():
    """Get network information for local access"""
    try:
        import socket
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
        print(f"🌐 Network Information:")
        print(f"   Hostname: {hostname}")
        print(f"   Local IP: {local_ip}")
        print(f"   Access URL: http://{local_ip}:5000")
        return local_ip
    except Exception as e:
        print(f"⚠️  Could not determine network information: {e}")
        return None

def main():
    print_banner()
    
    # Check Python version
    if not check_python_version():
        sys.exit(1)
    
    # Create directories
    create_directories()
    
    # Install dependencies
    if not install_dependencies():
        print("Please install dependencies manually: pip install -r requirements.txt")
        sys.exit(1)
    
    # Check Firebase configuration
    firebase_ok = check_firebase_config()
    
    # Get network info
    local_ip = get_network_info()
    
    print("\n" + "=" * 60)
    print("SETUP COMPLETE!")
    print("=" * 60)
    
    if not firebase_ok:
        print("\n⚠️  IMPORTANT: Firebase Configuration Required")
        print("1. Go to https://console.firebase.google.com/")
        print("2. Create a new project named 'theo-clothing-inventory'")
        print("3. Enable Firestore Database and Storage")
        print("4. Go to Project Settings > Service Accounts")
        print("5. Generate a new private key and download the JSON file")
        print("6. Replace the content of 'firebase-service-account.json' with your downloaded file")
        print()
    
    print("🚀 To start the application:")
    print("   python app.py")
    print()
    
    if local_ip:
        print("📱 To access from other devices on the same network:")
        print(f"   http://{local_ip}:5000")
        print()
    
    print("🔑 Default login credentials:")
    print("   Username: admin")
    print("   Password: admin123")
    print()
    print("⚠️  Remember to change the default password after first login!")

if __name__ == "__main__":
    main()
