#!/usr/bin/env python3
"""
Check users in Firebase for THEO CLOTHING INVENTORY SYSTEM
"""

import firebase_admin
from firebase_admin import credentials, firestore

def check_users():
    print("👥 Checking users in Firebase...")
    
    try:
        # Initialize Firebase if not already done
        if not firebase_admin._apps:
            cred = credentials.Certificate('firebase-service-account.json')
            firebase_admin.initialize_app(cred)
        
        db = firestore.client()
        
        # Get all users
        users_ref = db.collection('users')
        users = users_ref.stream()
        
        print(f"\n📊 Found {len(list(users_ref.stream()))} user(s):")
        print("-" * 50)
        
        for user in users_ref.stream():
            user_data = user.to_dict()
            print(f"👤 Username: {user_data.get('username')}")
            print(f"   Role: {user_data.get('role')}")
            print(f"   Created: {user_data.get('created_at')}")
            print(f"   ID: {user.id}")
            print()
        
    except Exception as e:
        print(f"❌ Error checking users: {e}")

if __name__ == "__main__":
    check_users()
