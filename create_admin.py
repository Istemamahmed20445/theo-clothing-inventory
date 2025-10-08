#!/usr/bin/env python3
"""
Create admin user in Firebase for THEO CLOTHING INVENTORY SYSTEM
"""

import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime

def create_admin_user():
    print("🔧 Creating admin user in Firebase...")
    
    try:
        # Initialize Firebase if not already done
        if not firebase_admin._apps:
            cred = credentials.Certificate('firebase-service-account.json')
            firebase_admin.initialize_app(cred)
            print("✅ Firebase initialized")
        
        db = firestore.client()
        
        # Check if admin user already exists
        users_ref = db.collection('users')
        admin_query = users_ref.where('username', '==', 'admin')
        existing_admin = admin_query.get()
        
        if existing_admin:
            print("✅ Admin user already exists")
            return True
        
        # Create admin user
        admin_data = {
            'username': 'admin',
            'password': 'admin123',
            'role': 'admin',
            'permissions': {
                'view_products': True,
                'add_products': True,
                'edit_products': True,
                'delete_products': True,
                'view_users': True,
                'add_users': True,
                'edit_users': True,
                'delete_users': True,
                'import_data': True,
                'export_data': True,
                'view_reports': True,
                'create_sales': True,
                'view_sales_orders': True
            },
            'created_at': datetime.now()
        }
        
        # Add admin user to Firebase
        doc_ref = db.collection('users').add(admin_data)
        print("✅ Admin user created successfully!")
        print("   Username: admin")
        print("   Password: admin123")
        print("   Role: admin")
        
        return True
        
    except Exception as e:
        print(f"❌ Error creating admin user: {e}")
        return False

if __name__ == "__main__":
    create_admin_user()
