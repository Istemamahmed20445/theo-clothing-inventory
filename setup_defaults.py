#!/usr/bin/env python3
"""
Setup default categories, sizes, and colors for THEO CLOTHING INVENTORY SYSTEM
"""

import firebase_admin
from firebase_admin import credentials, firestore
from datetime import datetime

def setup_defaults():
    print("🔧 Setting up default categories, sizes, and colors...")
    
    try:
        # Initialize Firebase if not already done
        if not firebase_admin._apps:
            cred = credentials.Certificate('firebase-service-account.json')
            firebase_admin.initialize_app(cred)
            print("✅ Firebase initialized")
        
        db = firestore.client()
        
        # Default categories
        default_categories = [
            'T-Shirt', 'Shirt', 'Pants', 'Dress', 'Jacket', 
            'Sweater', 'Skirt', 'Shorts', 'Jeans', 'Hoodie'
        ]
        
        # Default sizes
        default_sizes = [
            'XS', 'S', 'M', 'L', 'XL', 'XXL', 'XXXL'
        ]
        
        # Default colors
        default_colors = [
            {'name': 'Black', 'code': '#000000'},
            {'name': 'White', 'code': '#FFFFFF'},
            {'name': 'Red', 'code': '#FF0000'},
            {'name': 'Blue', 'code': '#0000FF'},
            {'name': 'Green', 'code': '#008000'},
            {'name': 'Yellow', 'code': '#FFFF00'},
            {'name': 'Pink', 'code': '#FFC0CB'},
            {'name': 'Purple', 'code': '#800080'},
            {'name': 'Orange', 'code': '#FFA500'},
            {'name': 'Gray', 'code': '#808080'},
            {'name': 'Navy', 'code': '#000080'},
            {'name': 'Brown', 'code': '#A52A2A'}
        ]
        
        # Add categories
        categories_ref = db.collection('categories')
        existing_categories = [doc.to_dict()['name'] for doc in categories_ref.stream()]
        
        for category in default_categories:
            if category not in existing_categories:
                category_data = {
                    'name': category,
                    'created_at': datetime.now(),
                    'created_by': 'system'
                }
                categories_ref.add(category_data)
                print(f"✅ Added category: {category}")
        
        # Add sizes
        sizes_ref = db.collection('sizes')
        existing_sizes = [doc.to_dict()['name'] for doc in sizes_ref.stream()]
        
        for size in default_sizes:
            if size not in existing_sizes:
                size_data = {
                    'name': size,
                    'created_at': datetime.now(),
                    'created_by': 'system'
                }
                sizes_ref.add(size_data)
                print(f"✅ Added size: {size}")
        
        # Add colors
        colors_ref = db.collection('colors')
        existing_colors = [doc.to_dict()['name'] for doc in colors_ref.stream()]
        
        for color in default_colors:
            if color['name'] not in existing_colors:
                color_data = {
                    'name': color['name'],
                    'code': color['code'],
                    'created_at': datetime.now(),
                    'created_by': 'system'
                }
                colors_ref.add(color_data)
                print(f"✅ Added color: {color['name']}")
        
        print("\n🎉 Default setup completed successfully!")
        print("You can now use the Categories, Sizes, and Colors management pages to customize them.")
        
    except Exception as e:
        print(f"❌ Error setting up defaults: {e}")

if __name__ == "__main__":
    setup_defaults()
