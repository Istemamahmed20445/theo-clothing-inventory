#!/usr/bin/env python3
"""
Update admin user permissions to include sales features
"""

import firebase_admin
from firebase_admin import credentials, firestore

def update_admin_permissions():
    print("🔧 Updating admin user permissions...")
    
    try:
        # Initialize Firebase if not already done
        if not firebase_admin._apps:
            cred = credentials.Certificate('firebase-service-account.json')
            firebase_admin.initialize_app(cred)
            print("✅ Firebase initialized")
        
        db = firestore.client()
        
        # Find admin user
        users_ref = db.collection('users')
        admin_query = users_ref.where('username', '==', 'admin')
        admin_docs = admin_query.get()
        
        if admin_docs:
            admin_doc = admin_docs[0]
            admin_ref = db.collection('users').document(admin_doc.id)
            
            # Update permissions
            admin_ref.update({
                'permissions.create_sales': True,
                'permissions.view_sales_orders': True
            })
            
            print("✅ Admin user permissions updated successfully!")
            print("   Added: create_sales, view_sales_orders")
        else:
            print("❌ Admin user not found")
        
    except Exception as e:
        print(f"❌ Error updating admin permissions: {e}")

if __name__ == "__main__":
    update_admin_permissions()
