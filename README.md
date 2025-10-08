# THEO CLOTHING INVENTORY SYSTEM

A comprehensive inventory management system for garment industry with production tracking, selling features, and role-based access control.

## Features

### Core Features
- **Product Management**: Add, edit, delete products with images
- **Barcode System**: Automatic barcode generation for products
- **Role-Based Access**: Admin, Moderator, and User roles with customizable permissions
- **Excel Import/Export**: Bulk import products from Excel files
- **Image Upload**: Product image storage using Firebase Storage
- **Responsive Design**: Works on both web and mobile devices
- **Currency**: All prices in Bangladeshi Taka (BDT)

### User Roles & Permissions
- **Admin**: Full access to all features
- **Moderator**: Configurable permissions (can be set by admin)
- **User**: Limited access (can be set by admin)

### Admin Panel Features
- Create and manage users
- Set custom permissions for each user
- View system statistics
- Monitor user activities

## Quick Start

### 1. Install Dependencies

```bash
pip3 install -r requirements.txt
```

### 2. Run the Application

```bash
python3 start.py
```

The application will be available at:
- Local: http://localhost:5001
- Network: http://YOUR_IP_ADDRESS:5001

### 3. Default Login

- **Username**: admin
- **Password**: admin123

## Firebase Configuration (Optional)

For production use, configure Firebase:

1. Go to [Firebase Console](https://console.firebase.google.com/)
2. Create a new project named "theo-clothing-inventory"
3. Enable Firestore Database
4. Enable Storage
5. Go to Project Settings > Service Accounts
6. Generate a new private key and download the JSON file
7. Replace the content of `firebase-service-account.json` with your downloaded file

**Note**: The system works in mock mode without Firebase for testing purposes.

## File Structure

```
inventory version 2.0/
├── app.py                          # Main Flask application
├── requirements.txt                # Python dependencies
├── firebase-service-account.json   # Firebase configuration
├── templates/                      # HTML templates
│   ├── base.html
│   ├── login.html
│   ├── dashboard.html
│   ├── products.html
│   ├── add_product.html
│   ├── admin.html
│   └── import_excel.html
├── static/                         # Static files
│   ├── css/
│   ├── js/
│   └── uploads/                    # Temporary upload folder
└── README.md
```

## Excel Import Format

Your Excel file should have the following columns:

| Column | Description | Required |
|--------|-------------|----------|
| name | Product name | Yes |
| category | Product category | Yes |
| size | Product size (XS, S, M, L, XL, XXL) | Yes |
| color | Product color | Yes |
| cost_price | Cost price in BDT | Yes |
| selling_price | Selling price in BDT | Yes |
| quantity | Quantity in stock | Yes |
| description | Product description | No |

## Permissions System

The system supports the following permissions:

- **view_products**: View product list
- **add_products**: Add new products
- **edit_products**: Edit existing products
- **delete_products**: Delete products
- **view_users**: View user list
- **add_users**: Add new users
- **edit_users**: Edit user information
- **delete_users**: Delete users
- **import_data**: Import data from Excel
- **export_data**: Export data to Excel
- **view_reports**: View reports and analytics

## Network Access

To access the system from other devices on the same network:

1. Find your computer's IP address:
   - Windows: `ipconfig`
   - Mac/Linux: `ifconfig`

2. Access from other devices using: `http://YOUR_IP_ADDRESS:5000`

## Security Notes

- Change the default admin password after first login
- The system uses Firebase for secure data storage
- All user passwords are stored securely
- Image uploads are validated for security

## Future Enhancements

The system is designed to be extensible. Future features can include:

- Sales tracking and reporting
- Purchase order management
- Supplier management
- Advanced analytics and dashboards
- Mobile app
- Barcode scanning
- Inventory alerts and notifications
- Multi-location support

## Support

For support or feature requests, please contact the development team.

## License

This software is proprietary to THEO CLOTHING.
