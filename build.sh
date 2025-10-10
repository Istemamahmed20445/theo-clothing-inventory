#!/bin/bash
# Build script for Render deployment

echo "Starting build process..."

# Upgrade pip first
pip install --upgrade pip

# Install system dependencies
apt-get update
apt-get install -y python3-dev

# Install Python packages
pip install -r requirements.txt

echo "Build completed successfully!"
