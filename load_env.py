#!/usr/bin/env python3
"""
Environment Variables Loader
This script loads environment variables from the environment_variables.env file
"""

import os
from dotenv import load_dotenv

def load_environment_variables():
    """Load environment variables from .env file"""
    env_file = os.path.join(os.path.dirname(__file__), 'environment_variables.env')
    
    if os.path.exists(env_file):
        load_dotenv(env_file)
        print("✅ Environment variables loaded successfully!")
        print(f"📁 Loaded from: {env_file}")
        return True
    else:
        print(f"❌ Environment file not found: {env_file}")
        return False

if __name__ == "__main__":
    load_environment_variables()
