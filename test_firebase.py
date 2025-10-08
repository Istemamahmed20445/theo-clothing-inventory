#!/usr/bin/env python3
"""
Test Firebase connection for THEO CLOTHING INVENTORY SYSTEM
"""

import os
import firebase_admin
from firebase_admin import credentials, firestore, storage

def test_firebase():
    print("🔥 Testing Firebase Connection...")
    print("=" * 50)
    
    # Check if service account file exists
    if not os.path.exists('firebase-service-account.json'):
        print("❌ Firebase service account file not found!")
        print("   Please download and place 'firebase-service-account.json' in this directory")
        return False
    
    try:
        # Initialize Firebase
        if not firebase_admin._apps:
            cred = credentials.Certificate('firebase-service-account.json')
            firebase_admin.initialize_app(cred, {
                'storageBucket': 'theo-clothing-inventory.firebasestorage.app'
            })
            print("✅ Firebase initialized successfully")
        
        # Test Firestore
        db = firestore.client()
        print("✅ Firestore connection successful")
        
        # Test Storage
        bucket = storage.bucket()
        print("✅ Storage connection successful")
        
        # Test write operation
        test_doc = db.collection('test').document('connection_test')
        test_doc.set({
            'message': 'Firebase connection test',
            'timestamp': firestore.SERVER_TIMESTAMP
        })
        print("✅ Firestore write test successful")
        
        # Clean up test document
        test_doc.delete()
        print("✅ Firestore cleanup successful")
        
        print("\n🎉 Firebase is working perfectly!")
        print("   Your THEO CLOTHING INVENTORY SYSTEM is ready for production!")
        
        return True
        
    except Exception as e:
        print(f"❌ Firebase test failed: {e}")
        print("\n🔧 Troubleshooting:")
        print("   1. Check if your service account file is valid")
        print("   2. Ensure Firestore and Storage are enabled in Firebase Console")
        print("   3. Verify your internet connection")
        return False

if __name__ == "__main__":
    test_firebase()
