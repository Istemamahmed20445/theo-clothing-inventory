# Firebase Security Rules for THEO CLOTHING INVENTORY SYSTEM

## 🔥 Firestore Database Rules

Copy and paste these rules into Firebase Console → Firestore Database → Rules

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    
    // Helper function to check if user is authenticated
    function isAuthenticated() {
      return request.auth != null;
    }
    
    // Helper function to check if user is admin
    function isAdmin() {
      return isAuthenticated() && 
             get(/databases/$(database)/documents/users/$(request.auth.uid)).data.role == 'admin';
    }
    
    // Helper function to check if user has specific permission
    function hasPermission(permission) {
      return isAuthenticated() && (
        isAdmin() || 
        get(/databases/$(database)/documents/users/$(request.auth.uid)).data.permissions[permission] == true
      );
    }
    
    // Users collection - only authenticated users can read their own data, admins can manage all users
    match /users/{userId} {
      allow read: if isAuthenticated() && (request.auth.uid == userId || hasPermission('view_users'));
      allow create: if isAdmin();
      allow update: if isAdmin() || request.auth.uid == userId;
      allow delete: if isAdmin();
    }
    
    // Products collection - users with permissions can read, only users with add/edit/delete permissions can modify
    match /products/{productId} {
      allow read: if isAuthenticated() && hasPermission('view_products');
      allow create: if hasPermission('add_products');
      allow update: if hasPermission('edit_products');
      allow delete: if hasPermission('delete_products');
    }
    
    // Sales collection - users with create_sales permission can read and create
    match /sales/{saleId} {
      allow read: if isAuthenticated() && (hasPermission('view_sales_orders') || hasPermission('create_sales'));
      allow create: if hasPermission('create_sales');
      allow update: if hasPermission('view_sales_orders');
      allow delete: if hasPermission('view_sales_orders');
    }
    
    // Customers collection - authenticated users can read, only users with permissions can modify
    match /customers/{customerId} {
      allow read: if isAuthenticated();
      allow create: if hasPermission('create_sales');
      allow update: if hasPermission('view_sales_orders');
      allow delete: if hasPermission('view_sales_orders');
    }
    
    // Categories, Sizes, Colors - authenticated users can read, only admins can modify
    match /categories/{categoryId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    match /sizes/{sizeId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    match /colors/{colorId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    // Activities collection - only admins can read
    match /activities/{activityId} {
      allow read: if isAdmin();
      allow write: if isAuthenticated();
    }
    
    // Deny all other collections
    match /{document=**} {
      allow read, write: if false;
    }
  }
}
```

---

## 📦 Firebase Storage Rules

Copy and paste these rules into Firebase Console → Storage → Rules

```javascript
rules_version = '2';
service firebase.storage {
  match /b/{bucket}/o {
    
    // Helper function to check if user is authenticated
    function isAuthenticated() {
      return request.auth != null;
    }
    
    // Helper function to check if user is admin
    function isAdmin() {
      return isAuthenticated() && 
             firestore.get(/databases/(default)/documents/users/$(request.auth.uid)).data.role == 'admin';
    }
    
    // Product images - authenticated users can read, users with add_products permission can upload
    match /product-images/{imageId} {
      allow read: if isAuthenticated();
      allow write: if isAuthenticated() && (
        isAdmin() || 
        firestore.get(/databases/(default)/documents/users/$(request.auth.uid)).data.permissions.add_products == true
      );
    }
    
    // User uploads - users can only upload their own files
    match /uploads/{userId}/{fileName} {
      allow read: if isAuthenticated();
      allow write: if isAuthenticated() && request.auth.uid == userId;
    }
    
    // Public files - anyone authenticated can read
    match /public/{fileName} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    // Deny all other files
    match /{allPaths=**} {
      allow read, write: if false;
    }
  }
}
```

---

## 🔒 Recommended Production Rules (More Restrictive)

### Firestore Database (Production)

```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    
    function isAuthenticated() {
      return request.auth != null;
    }
    
    function isAdmin() {
      return isAuthenticated() && 
             get(/databases/$(database)/documents/users/$(request.auth.uid)).data.role == 'admin';
    }
    
    function hasPermission(permission) {
      return isAuthenticated() && (
        isAdmin() || 
        get(/databases/$(database)/documents/users/$(request.auth.uid)).data.permissions[permission] == true
      );
    }
    
    // Users - strict access
    match /users/{userId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    // Products - strict permission checks
    match /products/{productId} {
      allow read: if hasPermission('view_products');
      allow create: if hasPermission('add_products');
      allow update: if hasPermission('edit_products');
      allow delete: if hasPermission('delete_products');
    }
    
    // Sales - strict access
    match /sales/{saleId} {
      allow read, write: if hasPermission('view_sales_orders') || hasPermission('create_sales');
    }
    
    // Customers - authenticated users can read, admins can modify
    match /customers/{customerId} {
      allow read: if isAuthenticated();
      allow write: if hasPermission('view_sales_orders');
    }
    
    // Static collections - read only for non-admins
    match /categories/{categoryId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    match /sizes/{sizeId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    match /colors/{colorId} {
      allow read: if isAuthenticated();
      allow write: if isAdmin();
    }
    
    // Activities - admin only
    match /activities/{activityId} {
      allow read: if isAdmin();
      allow write: if isAuthenticated();
    }
  }
}
```

### Storage (Production)

```javascript
rules_version = '2';
service firebase.storage {
  match /b/{bucket}/o {
    
    function isAuthenticated() {
      return request.auth != null;
    }
    
    function isAdmin() {
      return isAuthenticated() && 
             firestore.get(/databases/(default)/documents/users/$(request.auth.uid)).data.role == 'admin';
    }
    
    // Product images with size and type restrictions
    match /product-images/{imageId} {
      allow read: if isAuthenticated();
      allow write: if isAuthenticated() && 
                      request.resource.size < 5 * 1024 * 1024 && // Max 5MB
                      request.resource.contentType.matches('image/.*') &&
                      (isAdmin() || firestore.get(/databases/(default)/documents/users/$(request.auth.uid)).data.permissions.add_products == true);
    }
    
    // User files - size restricted
    match /uploads/{userId}/{fileName} {
      allow read: if isAuthenticated();
      allow write: if isAuthenticated() && 
                      request.auth.uid == userId &&
                      request.resource.size < 10 * 1024 * 1024; // Max 10MB
    }
    
    // Public files - admin only write
    match /public/{fileName} {
      allow read: if isAuthenticated();
      allow write: if isAdmin() && request.resource.size < 2 * 1024 * 1024; // Max 2MB
    }
  }
}
```

---

## 📝 How to Apply These Rules

### For Firestore Database:
1. Go to [Firebase Console](https://console.firebase.google.com)
2. Select your project: **theo-clothing-inventory**
3. Navigate to **Firestore Database** → **Rules** tab
4. Copy the **Firestore Database Rules** from above
5. Paste into the rules editor
6. Click **Publish**

### For Storage:
1. In Firebase Console, navigate to **Storage** → **Rules** tab
2. Copy the **Firebase Storage Rules** from above
3. Paste into the rules editor
4. Click **Publish**

---

## ✅ Testing the Rules

After applying the rules, your application should:
- ✅ Allow authenticated users to access their authorized data
- ✅ Prevent unauthorized access to sensitive information
- ✅ Enforce permission-based access control
- ✅ Allow admin users full access

---

## ⚠️ Important Notes

1. **Replace authentication logic**: The rules above assume you're using Firebase Authentication. Since your app currently uses session-based authentication with username/password stored in Firestore, you may need to adjust the `isAuthenticated()` function based on your actual implementation.

2. **Test Mode Warning**: These rules are production-ready. Your current test mode will expire tomorrow, so apply these rules before that happens.

3. **Permission System**: The rules use your existing permission structure where each user has a `permissions` object with boolean values for each permission type.

4. **Storage Limitations**: The production rules include file size limits (5MB for images, 10MB for user files) to prevent abuse.
