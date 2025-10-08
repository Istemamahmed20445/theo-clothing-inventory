#!/usr/bin/env python3
"""
Create a sample Excel template for product import
"""

from openpyxl import Workbook
from datetime import datetime

def create_sample_template():
    """Create a sample Excel template with sample data"""
    
    # Sample data
    sample_data = [
        {
            'name': 'Cotton T-Shirt',
            'category': 'T-Shirt',
            'size': 'M',
            'color': 'Blue',
            'cost_price': 250.00,
            'selling_price': 400.00,
            'quantity': 50,
            'description': 'Comfortable cotton t-shirt for daily wear'
        },
        {
            'name': 'Denim Jeans',
            'category': 'Pants',
            'size': 'L',
            'color': 'Blue',
            'cost_price': 800.00,
            'selling_price': 1200.00,
            'quantity': 30,
            'description': 'Classic denim jeans with modern fit'
        },
        {
            'name': 'Summer Dress',
            'category': 'Dress',
            'size': 'S',
            'color': 'Red',
            'cost_price': 600.00,
            'selling_price': 900.00,
            'quantity': 25,
            'description': 'Light summer dress perfect for hot weather'
        },
        {
            'name': 'Hoodie',
            'category': 'Jacket',
            'size': 'XL',
            'color': 'Black',
            'cost_price': 700.00,
            'selling_price': 1000.00,
            'quantity': 40,
            'description': 'Warm hoodie for winter season'
        },
        {
            'name': 'Formal Shirt',
            'category': 'Shirt',
            'size': 'M',
            'color': 'White',
            'cost_price': 500.00,
            'selling_price': 750.00,
            'quantity': 35,
            'description': 'Professional formal shirt for office wear'
        },
        {
            'name': 'Skirt',
            'category': 'Skirt',
            'size': 'S',
            'color': 'Navy',
            'cost_price': 400.00,
            'selling_price': 600.00,
            'quantity': 20,
            'description': 'Elegant skirt for formal occasions'
        },
        {
            'name': 'Shorts',
            'category': 'Shorts',
            'size': 'L',
            'color': 'Khaki',
            'cost_price': 300.00,
            'selling_price': 450.00,
            'quantity': 45,
            'description': 'Comfortable shorts for casual wear'
        },
        {
            'name': 'Sweater',
            'category': 'Sweater',
            'size': 'M',
            'color': 'Gray',
            'cost_price': 650.00,
            'selling_price': 950.00,
            'quantity': 28,
            'description': 'Warm sweater for cold weather'
        }
    ]
    
    # Create workbook and worksheet
    wb = Workbook()
    ws = wb.active
    ws.title = "Products"
    
    # Add headers
    headers = ['name', 'category', 'size', 'color', 'cost_price', 'selling_price', 'quantity', 'description']
    for col, header in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=header)
    
    # Add data
    for row, data in enumerate(sample_data, 2):
        for col, header in enumerate(headers, 1):
            ws.cell(row=row, column=col, value=data[header])
    
    # Save file
    filename = 'theo_clothing_import_template.xlsx'
    wb.save(filename)
    
    print(f"✅ Sample template created: {filename}")
    print(f"📊 Contains {len(sample_data)} sample products")
    print("\nColumns included:")
    for header in headers:
        print(f"  - {header}")
    
    print(f"\n💡 You can use this file as a template for importing your products.")
    print(f"   Just replace the sample data with your actual product information.")

if __name__ == "__main__":
    create_sample_template()
