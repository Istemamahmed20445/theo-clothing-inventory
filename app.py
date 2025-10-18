from flask import Flask, render_template, request, jsonify, session, redirect, url_for, flash, send_file, make_response
import firebase_admin
from firebase_admin import credentials, firestore, storage
from google.cloud.firestore_v1 import FieldFilter
import os
from datetime import datetime, timedelta, timezone
try:
    import pandas as pd
    import matplotlib.pyplot as plt
    import matplotlib
    matplotlib.use('Agg')  # Use non-interactive backend
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False
    # pandas/matplotlib not available - using fallback methods
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
import qrcode
import barcode
from barcode.writer import ImageWriter
from PIL import Image
import io
from io import BytesIO
import base64
from werkzeug.utils import secure_filename
import json
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors as rl_colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
import functools
import time
from threading import Lock

app = Flask(__name__)
app.secret_key = 'theo_clothing_secret_key_2024'

# Timezone configuration for Bangladesh (UTC+6)
BD_TIMEZONE = timezone(timedelta(hours=6))

def get_bd_time():
    """Get current time in Bangladesh timezone"""
    return datetime.now(BD_TIMEZONE)

# Performance optimization: Simple in-memory cache
class SimpleCache:
    def __init__(self, default_ttl=300):  # 5 minutes default TTL
        self.cache = {}
        self.default_ttl = default_ttl
        self.lock = Lock()
    
    def get(self, key):
        with self.lock:
            if key in self.cache:
                value, timestamp = self.cache[key]
                if time.time() - timestamp < self.default_ttl:
                    return value
                else:
                    del self.cache[key]
            return None
    
    def set(self, key, value, ttl=None):
        with self.lock:
            self.cache[key] = (value, time.time())
    
    def clear(self):
        with self.lock:
            self.cache.clear()

# Global cache instance
cache = SimpleCache()

# Performance decorator for caching
def cache_result(ttl=300, key_prefix=""):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            cache_key = f"{key_prefix}_{func.__name__}_{hash(str(args) + str(kwargs))}"
            cached_result = cache.get(cache_key)
            if cached_result is not None:
                return cached_result
            
            result = func(*args, **kwargs)
            cache.set(cache_key, result, ttl)
            return result
        return wrapper
    return decorator

# OPTIMIZATION: Helper function to get names from IDs with caching
@cache_result(ttl=600, key_prefix="name_lookup")  # Cache for 10 minutes
def get_name_from_id(collection_name, item_id):
    """Get name from ID with caching to reduce database calls"""
    if not item_id:
        return 'N/A'
    
    try:
        doc_ref = db.collection(collection_name).document(item_id)
        doc = doc_ref.get()
        if doc.exists:
            return doc.to_dict().get('name', 'N/A')
        return 'N/A'
    except:
        return 'N/A'

# OPTIMIZATION: Batch lookup for multiple IDs
@cache_result(ttl=600, key_prefix="batch_names")
def batch_get_names(collection_name, item_ids):
    """Get multiple names in batch to reduce database calls"""
    if not item_ids:
        return {}
    
    names = {}
    try:
        # Use batch get for better performance
        docs = db.collection(collection_name).where('__name__', 'in', list(item_ids)).stream()
        for doc in docs:
            names[doc.id] = doc.to_dict().get('name', 'N/A')
        
        # Fill missing IDs with 'N/A'
        for item_id in item_ids:
            if item_id not in names:
                names[item_id] = 'N/A'
                
    except:
        # Fallback to individual lookups
        for item_id in item_ids:
            names[item_id] = get_name_from_id(collection_name, item_id)
    
    return names

# OPTIMIZATION: Add performance monitoring decorator
def monitor_performance(func):
    """Decorator to monitor function performance"""
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start_time = time.time()
        result = func(*args, **kwargs)
        end_time = time.time()
        
        execution_time = end_time - start_time
        if execution_time > 1.0 and os.environ.get('DEBUG', 'False').lower() == 'true':  # Log slow operations in debug mode only
            print(f"SLOW OPERATION: {func.__name__} took {execution_time:.2f} seconds")
        
        return result
    return wrapper

# OPTIMIZATION: Cache invalidation helpers
def clear_cache_pattern(pattern):
    """Clear cache entries matching a pattern"""
    with cache.lock:
        keys_to_remove = [key for key in cache.cache.keys() if pattern in key]
        for key in keys_to_remove:
            del cache.cache[key]

def clear_products_cache():
    """Clear products-related cache"""
    clear_cache_pattern("products")
    clear_cache_pattern("name_lookup")
    clear_cache_pattern("batch_names")

# Custom filter for WhatsApp phone number formatting
@app.template_filter('whatsapp_phone')
def whatsapp_phone(phone):
    """Format phone number for WhatsApp links"""
    if not phone:
        return ''
    
    # Remove any spaces or special characters
    phone = str(phone).replace(' ', '').replace('-', '').replace('(', '').replace(')', '')
    
    # Remove +88 prefix if present
    if phone.startswith('+88'):
        phone = phone[3:]
    
    # Remove leading 0 if present
    if phone.startswith('0'):
        phone = phone[1:]
    
    # Add 880 prefix for Bangladesh
    if not phone.startswith('880'):
        phone = '880' + phone
    
    return phone

# Login required decorator
def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

# Firebase configuration
db = None
bucket = None

def initialize_firebase():
    global db, bucket
    try:
        if not firebase_admin._apps:
            # Check if Firebase service account file exists and is valid
            if os.path.exists('firebase-service-account.json'):
                cred = credentials.Certificate('firebase-service-account.json')
                firebase_admin.initialize_app(cred, {
                    'storageBucket': 'theo-clothing-inventory.firebasestorage.app'
                })
                db = firestore.client()
                bucket = storage.bucket()
                if os.environ.get('DEBUG', 'False').lower() == 'true':
                    print("✅ Firebase initialized successfully")
            else:
                if os.environ.get('DEBUG', 'False').lower() == 'true':
                    print("⚠️  Firebase service account file not found. Using mock mode.")
                # Create mock database for testing
                db = MockDatabase()
                bucket = MockStorage()
        else:
            db = firestore.client()
            bucket = storage.bucket()
    except Exception as e:
        if os.environ.get('DEBUG', 'False').lower() == 'true':
            print(f"⚠️  Firebase initialization failed: {e}")
            print("Using mock mode for testing.")
        db = MockDatabase()
        bucket = MockStorage()

# Mock classes for testing without Firebase
class MockDatabase:
    def __init__(self):
        self.data = {
            'users': [],
            'products': [],
            'activities': []
        }
    
    def collection(self, name):
        return MockCollection(self.data.get(name, []))
    
    def add(self, data):
        return f"mock_id_{len(self.data)}"

class MockCollection:
    def __init__(self, data):
        self.data = data
    
    def add(self, data):
        doc_id = f"mock_id_{len(self.data)}"
        self.data.append({'id': doc_id, 'data': data})
        return MockDocument(doc_id, data)
    
    def where(self, field, operator, value):
        return MockQuery(self.data, field, operator, value)
    
    def order_by(self, field, direction=None):
        return MockQuery(self.data, order_by=field, direction=direction)
    
    def limit(self, count):
        return MockQuery(self.data, limit=count)
    
    def stream(self):
        for item in self.data:
            yield MockDocument(item['id'], item['data'])
    
    def get(self):
        return MockQueryResult(self.data)

class MockQuery:
    def __init__(self, data, field=None, operator=None, value=None, order_by=None, direction=None, limit=None):
        self.data = data
        self.field = field
        self.operator = operator
        self.value = value
        self.order_by = order_by
        self.direction = direction
        self.limit = limit
    
    def where(self, field, operator, value):
        return MockQuery(self.data, field, operator, value)
    
    def order_by(self, field, direction=None):
        return MockQuery(self.data, order_by=field, direction=direction)
    
    def limit(self, count):
        return MockQuery(self.data, limit=count)
    
    def stream(self):
        filtered_data = self.data
        if self.field and self.operator and self.value:
            filtered_data = [item for item in self.data if item['data'].get(self.field) == self.value]
        
        if self.order_by:
            filtered_data = sorted(filtered_data, key=lambda x: x['data'].get(self.order_by, ''))
            if self.direction and 'DESC' in str(self.direction):
                filtered_data.reverse()
        
        if self.limit:
            filtered_data = filtered_data[:self.limit]
        
        for item in filtered_data:
            yield MockDocument(item['id'], item['data'])
    
    def get(self):
        return MockQueryResult(self.data)

class MockQueryResult:
    def __init__(self, data):
        self.data = data

class MockDocument:
    def __init__(self, id, data):
        self.id = id
        self.data = data
    
    def to_dict(self):
        return self.data

class MockStorage:
    def blob(self, path):
        return MockBlob(path)

class MockBlob:
    def __init__(self, path):
        self.path = path
        self.public_url = f"https://mock-storage.com/{path}"
    
    def upload_from_filename(self, filename):
        pass
    
    def make_public(self):
        pass

# Initialize Firebase
initialize_firebase()

# Configuration
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Create upload folder if it doesn't exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_barcode(product_id):
    """Generate barcode for product"""
    code128 = barcode.get_barcode_class('code128')
    barcode_instance = code128(product_id, writer=ImageWriter())
    buffer = io.BytesIO()
    barcode_instance.write(buffer)
    buffer.seek(0)
    return buffer

def generate_qr_code(product_id):
    """Generate QR code for product"""
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(product_id)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    img.save(buffer, format='PNG')
    buffer.seek(0)
    return buffer

@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return redirect(url_for('dashboard'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        # Check user in Firebase
        users_ref = db.collection('users')
        query = users_ref.where('username', '==', username).where('password', '==', password)
        docs = query.stream()
        
        user = None
        for doc in docs:
            user = doc.to_dict()
            user['id'] = doc.id
            break
        
        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['permissions'] = user.get('permissions', {})
            return redirect(url_for('dashboard'))
        else:
            flash('Invalid username or password', 'error')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/dashboard')
@monitor_performance
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get dashboard data based on user role
    user_role = session.get('role')
    permissions = session.get('permissions', {})
    
    # OPTIMIZATION: Cache dashboard stats for 2 minutes
    cache_key = f"dashboard_stats_{user_role}"
    cached_stats = cache.get(cache_key)
    
    if cached_stats:
        total_products, total_value, recent_activities = cached_stats
    else:
        # Get basic stats with optimized queries
        products_ref = db.collection('products')
        products = list(products_ref.stream())
        
        total_products = len(products)
        total_value = sum([float(doc.to_dict().get('total_value', 0)) for doc in products])
        
        # Get recent activities with limit
        activities_ref = db.collection('activities').order_by('timestamp', direction=firestore.Query.DESCENDING).limit(10)
        recent_activities = list(activities_ref.stream())
        
        # Cache for 2 minutes
        cache.set(cache_key, (total_products, total_value, recent_activities), 120)
    
    # Get current date for date pickers
    current_date = datetime.now().strftime('%Y-%m-%d')
    
    return render_template('dashboard.html', 
                         user_role=user_role,
                         permissions=permissions,
                         total_products=total_products,
                         total_value=total_value,
                         recent_activities=recent_activities,
                         current_date=current_date)

@app.route('/products')
@monitor_performance
def products():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_products', False):
        flash('You do not have permission to view products', 'error')
        return redirect(url_for('dashboard'))
    
    # OPTIMIZATION: Cache products data for 5 minutes
    cache_key = "products_with_categories"
    cached_data = cache.get(cache_key)
    
    if cached_data:
        products_with_categories, category_map = cached_data
    else:
        products_ref = db.collection('products')
        products = list(products_ref.stream())
        
        # Get categories for mapping
        categories_ref = db.collection('categories')
        categories = list(categories_ref.stream())
        category_map = {cat.id: cat.to_dict()['name'] for cat in categories}
    
        # Add category names to products
        products_with_categories = []
        for product in products:
            product_data = product.to_dict()
            category_id = product_data.get('category')
            if category_id and category_id in category_map:
                product_data['category_name'] = category_map[category_id]
            else:
                product_data['category_name'] = 'Unknown'
            
            # Create a mock object with the updated data
            class ProductWithCategory:
                def __init__(self, product_id, data):
                    self.id = product_id
                    self._data = data
                
                def to_dict(self):
                    return self._data
            
            products_with_categories.append(ProductWithCategory(product.id, product_data))
        
        # Cache the processed data for 5 minutes
        cache.set(cache_key, (products_with_categories, category_map), 300)
    
    return render_template('products.html', products=products_with_categories)

@app.route('/api/categories')
def api_categories():
    """API endpoint to get categories as JSON"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        categories_ref = db.collection('categories')
        categories = list(categories_ref.stream())
        category_list = [{'id': cat.id, 'name': cat.to_dict()['name']} for cat in categories]
        return jsonify({'categories': category_list})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/delete_product/<product_id>', methods=['DELETE'])
def delete_product(product_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('delete_products', False):
        return jsonify({'success': False, 'error': 'Permission denied'}), 403
    
    try:
        # Delete the product from Firebase
        product_ref = db.collection('products').document(product_id)
        product_doc = product_ref.get()
        
        if not product_doc.exists:
            return jsonify({'success': False, 'error': 'Product not found'}), 404
        
        # Delete the product
        product_ref.delete()
        
        # OPTIMIZATION: Clear cache after product deletion
        clear_products_cache()
        
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/view_product/<product_id>')
def view_product(product_id):
    """View product details"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('view_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    try:
        # Get product from Firebase
        product_ref = db.collection('products').document(product_id)
        product_doc = product_ref.get()
        
        if not product_doc.exists:
            return jsonify({'error': 'Product not found'}), 404
        
        product_data = product_doc.to_dict()
        product_data['id'] = product_doc.id
        
        # Get category name
        if product_data.get('category'):
            category_ref = db.collection('categories').document(product_data['category'])
            category_doc = category_ref.get()
            if category_doc.exists:
                product_data['category_name'] = category_doc.to_dict().get('name', 'Unknown')
            else:
                product_data['category_name'] = 'Unknown'
        else:
            product_data['category_name'] = 'Unknown'
        
        return jsonify({'success': True, 'product': product_data})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/edit_product/<product_id>', methods=['GET', 'POST'])
def edit_product(product_id):
    """Edit product details"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('edit_products', False):
        flash('You do not have permission to edit products', 'error')
        return redirect(url_for('products'))
    
    try:
        # Get product from Firebase
        product_ref = db.collection('products').document(product_id)
        product_doc = product_ref.get()
        
        if not product_doc.exists:
            flash('Product not found', 'error')
            return redirect(url_for('products'))
        
        product_data = product_doc.to_dict()
        product_data['id'] = product_doc.id
        
        if request.method == 'POST':
            # Update product data
            name = request.form['name']
            category = request.form['category']
            selling_price = float(request.form['selling_price'])
            description = request.form.get('description', '')
            
            # Handle image upload
            image_url = product_data.get('image_url', '')
            if 'image' in request.files:
                file = request.files['image']
                if file and allowed_file(file.filename):
                    filename = secure_filename(f"{product_id}_{file.filename}")
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                    file.save(filepath)
                    
                    # Upload to Firebase Storage
                    blob = bucket.blob(f"products/{filename}")
                    blob.upload_from_filename(filepath)
                    blob.make_public()
                    image_url = blob.public_url
                    
                    # Remove local file
                    os.remove(filepath)
            
            # Update product document
            update_data = {
                'name': name,
                'category': category,
                'selling_price': selling_price,
                'description': description,
                'image_url': image_url,
                'updated_at': datetime.now(),
                'updated_by': session['user_id']
            }
            
            product_ref.update(update_data)
            
            # Log activity
            activity_data = {
                'action': 'Product Updated',
                'details': f"Updated product: {name} (ID: {product_id})",
                'user_id': session['user_id'],
                'username': session['username'],
                'timestamp': datetime.now()
            }
            db.collection('activities').add(activity_data)
            
            flash('Product updated successfully!', 'success')
            return redirect(url_for('products'))
        
        # Get categories for the form
        categories_ref = db.collection('categories')
        categories = list(categories_ref.stream())
        
        return render_template('edit_product.html', product=product_data, categories=categories)
        
    except Exception as e:
        flash(f'Error: {str(e)}', 'error')
        return redirect(url_for('products'))

@app.route('/add_product', methods=['GET', 'POST'])
def add_product():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('add_products', False):
        flash('You do not have permission to add products', 'error')
        return redirect(url_for('products'))
    
    if request.method == 'POST':
        # Get form data
        name = request.form['name']
        category = request.form['category']
        selling_price = float(request.form['selling_price'])
        description = request.form.get('description', '')
        
        # Generate product ID and barcode
        product_id = f"THEO{datetime.now().strftime('%Y%m%d%H%M%S')}"
        
        # Handle image upload
        image_url = ''
        if 'image' in request.files:
            file = request.files['image']
            if file and allowed_file(file.filename):
                filename = secure_filename(f"{product_id}_{file.filename}")
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                
                # Upload to Firebase Storage
                blob = bucket.blob(f"products/{filename}")
                blob.upload_from_filename(filepath)
                blob.make_public()
                image_url = blob.public_url
                
                # Remove local file
                os.remove(filepath)
        
        # Create product document
        product_data = {
            'product_id': product_id,
            'name': name,
            'category': category,
            'selling_price': selling_price,
            'description': description,
            'image_url': image_url,
            'created_at': datetime.now(),
            'created_by': session['user_id']
        }
        
        # Save to Firebase
        db.collection('products').add(product_data)
        
        # OPTIMIZATION: Clear cache after product addition
        clear_products_cache()
        
        # Log activity
        activity_data = {
            'action': 'Product Added',
            'details': f"Added product: {name} (ID: {product_id})",
            'user_id': session['user_id'],
            'username': session['username'],
            'timestamp': datetime.now()
        }
        db.collection('activities').add(activity_data)
        
        flash('Product added successfully!', 'success')
        return redirect(url_for('products'))
    
    return render_template('add_product.html')

@app.route('/admin')
def admin_panel():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Admin privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    # Get all users
    users_ref = db.collection('users')
    users = list(users_ref.stream())
    
    # Calculate user counts by role
    total_users = len(users)
    admin_count = 0
    moderator_count = 0
    user_count = 0
    
    for user in users:
        user_data = user.to_dict()
        role = user_data.get('role', 'user')
        if role == 'admin':
            admin_count += 1
        elif role == 'moderator':
            moderator_count += 1
        else:
            user_count += 1
    
    return render_template('admin.html', 
                         users=users, 
                         total_users=total_users,
                         admin_count=admin_count,
                         moderator_count=moderator_count,
                         user_count=user_count)

@app.route('/create_user', methods=['POST'])
def create_user():
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'error': 'Access denied'}), 403
    
    data = request.get_json()
    
    # Create new user
    user_data = {
        'username': data['username'],
        'password': data['password'],
        'role': data['role'],
        'permissions': data.get('permissions', {}),
        'created_at': datetime.now(),
        'created_by': session['user_id']
    }
    
    # Check if username already exists
    users_ref = db.collection('users')
    query = users_ref.where('username', '==', data['username'])
    if query.get():
        return jsonify({'error': 'Username already exists'}), 400
    
    # Add user to Firebase
    db.collection('users').add(user_data)
    
    return jsonify({'success': True})

@app.route('/edit_user/<user_id>', methods=['POST'])
def edit_user(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'error': 'Access denied'}), 403
    
    data = request.get_json()
    
    try:
        # Get user document
        user_ref = db.collection('users').document(user_id)
        user_doc = user_ref.get()
        
        if not user_doc.exists:
            return jsonify({'error': 'User not found'}), 404
        
        # Update user data
        update_data = {}
        
        if 'username' in data:
            # Check if username already exists (excluding current user)
            users_ref = db.collection('users')
            query = users_ref.where('username', '==', data['username'])
            existing_users = query.get()
            
            for existing_user in existing_users:
                if existing_user.id != user_id:
                    return jsonify({'error': 'Username already exists'}), 400
            
            update_data['username'] = data['username']
        
        if 'password' in data and data['password']:
            update_data['password'] = data['password']
        
        if 'role' in data:
            update_data['role'] = data['role']
        
        if 'permissions' in data:
            update_data['permissions'] = data['permissions']
        
        update_data['updated_at'] = datetime.now()
        update_data['updated_by'] = session['user_id']
        
        # Update user in Firebase
        user_ref.update(update_data)
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/delete_user/<user_id>', methods=['POST'])
def delete_user(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'error': 'Access denied'}), 403
    
    # Prevent deleting self
    if user_id == session['user_id']:
        return jsonify({'error': 'Cannot delete your own account'}), 400
    
    try:
        # Check if user exists
        user_ref = db.collection('users').document(user_id)
        user_doc = user_ref.get()
        
        if not user_doc.exists:
            return jsonify({'error': 'User not found'}), 404
        
        # Delete user from Firebase
        user_ref.delete()
        
        return jsonify({'success': True})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/get_user/<user_id>')
def get_user(user_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'error': 'Access denied'}), 403
    
    try:
        user_ref = db.collection('users').document(user_id)
        user_doc = user_ref.get()
        
        if not user_doc.exists:
            return jsonify({'error': 'User not found'}), 404
        
        user_data = user_doc.to_dict()
        user_data['id'] = user_doc.id
        
        return jsonify({'success': True, 'user': user_data})
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/categories')
def categories():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_products', False):
        flash('You do not have permission to view categories', 'error')
        return redirect(url_for('dashboard'))
    
    categories_ref = db.collection('categories')
    categories = list(categories_ref.stream())
    
    return render_template('categories.html', categories=categories)

@app.route('/add_category', methods=['POST'])
def add_category():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('add_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    category_name = data.get('name', '').strip()
    
    if not category_name:
        return jsonify({'error': 'Category name is required'}), 400
    
    # Check if category already exists
    categories_ref = db.collection('categories')
    existing = categories_ref.where('name', '==', category_name).get()
    if existing:
        return jsonify({'error': 'Category already exists'}), 400
    
    # Add new category
    category_data = {
        'name': category_name,
        'created_at': datetime.now(),
        'created_by': session['user_id']
    }
    
    doc_ref = db.collection('categories').add(category_data)
    
    # Log activity
    activity_data = {
        'action': 'Category Added',
        'details': f"Added category: {category_name}",
        'user_id': session['user_id'],
        'username': session['username'],
        'timestamp': datetime.now()
    }
    db.collection('activities').add(activity_data)
    
    return jsonify({'success': True, 'id': doc_ref[1].id, 'name': category_name})

@app.route('/edit_category', methods=['POST'])
def edit_category():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('edit_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    category_id = data.get('id')
    new_name = data.get('name', '').strip()
    
    if not category_id or not new_name:
        return jsonify({'error': 'Category ID and name are required'}), 400
    
    # Check if new name already exists (excluding current category)
    categories_ref = db.collection('categories')
    existing = categories_ref.where('name', '==', new_name).get()
    for doc in existing:
        if doc.id != category_id:
            return jsonify({'error': 'Category name already exists'}), 400
    
    # Update category
    category_ref = db.collection('categories').document(category_id)
    category_ref.update({'name': new_name})
    
    # Log activity
    activity_data = {
        'action': 'Category Updated',
        'details': f"Updated category to: {new_name}",
        'user_id': session['user_id'],
        'username': session['username'],
        'timestamp': datetime.now()
    }
    db.collection('activities').add(activity_data)
    
    return jsonify({'success': True})

@app.route('/delete_category', methods=['POST'])
def delete_category():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('delete_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    category_id = data.get('id')
    
    if not category_id:
        return jsonify({'error': 'Category ID is required'}), 400
    
    # Check if category is used in products
    products_ref = db.collection('products')
    products_using_category = products_ref.where('category', '==', category_id).get()
    
    if products_using_category:
        return jsonify({'error': 'Cannot delete category. It is used in products.'}), 400
    
    # Get category name for logging
    category_ref = db.collection('categories').document(category_id)
    category_doc = category_ref.get()
    category_name = category_doc.to_dict().get('name', 'Unknown') if category_doc.exists else 'Unknown'
    
    # Delete category
    category_ref.delete()
    
    # Log activity
    activity_data = {
        'action': 'Category Deleted',
        'details': f"Deleted category: {category_name}",
        'user_id': session['user_id'],
        'username': session['username'],
        'timestamp': datetime.now()
    }
    db.collection('activities').add(activity_data)
    
    return jsonify({'success': True})

@app.route('/sizes')
def sizes():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_products', False):
        flash('You do not have permission to view sizes', 'error')
        return redirect(url_for('dashboard'))
    
    sizes_ref = db.collection('sizes')
    sizes = list(sizes_ref.stream())
    
    return render_template('sizes.html', sizes=sizes)

@app.route('/add_size', methods=['POST'])
def add_size():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('add_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    size_name = data.get('name', '').strip()
    
    if not size_name:
        return jsonify({'error': 'Size name is required'}), 400
    
    # Check if size already exists
    sizes_ref = db.collection('sizes')
    existing = sizes_ref.where('name', '==', size_name).get()
    if existing:
        return jsonify({'error': 'Size already exists'}), 400
    
    # Add new size
    size_data = {
        'name': size_name,
        'created_at': datetime.now(),
        'created_by': session['user_id']
    }
    
    doc_ref = db.collection('sizes').add(size_data)
    
    return jsonify({'success': True, 'id': doc_ref[1].id, 'name': size_name})

@app.route('/edit_size/<size_id>', methods=['PUT'])
def edit_size(size_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('add_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    size_name = data.get('name', '').strip()
    
    if not size_name:
        return jsonify({'error': 'Size name is required'}), 400
    
    try:
        # Check if size exists
        size_ref = db.collection('sizes').document(size_id)
        size_doc = size_ref.get()
        
        if not size_doc.exists:
            return jsonify({'error': 'Size not found'}), 404
        
        # Check if new name already exists (excluding current size)
        sizes_ref = db.collection('sizes')
        existing = sizes_ref.where('name', '==', size_name).get()
        for doc in existing:
            if doc.id != size_id:
                return jsonify({'error': 'Size name already exists'}), 400
        
        # Update the size
        size_ref.update({
            'name': size_name,
            'updated_at': datetime.now(),
            'updated_by': session['user_id']
        })
        
        return jsonify({'success': True, 'name': size_name})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/delete_size/<size_id>', methods=['DELETE'])
def delete_size(size_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('add_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    try:
        # Check if size exists
        size_ref = db.collection('sizes').document(size_id)
        size_doc = size_ref.get()
        
        if not size_doc.exists:
            return jsonify({'error': 'Size not found'}), 404
        
        # Delete the size
        size_ref.delete()
        
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/colors')
def colors():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_products', False):
        flash('You do not have permission to view colors', 'error')
        return redirect(url_for('dashboard'))
    
    colors_ref = db.collection('colors')
    colors = list(colors_ref.stream())
    
    return render_template('colors.html', colors=colors)

@app.route('/add_color', methods=['POST'])
def add_color():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('add_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    color_name = data.get('name', '').strip()
    color_code = data.get('code', '#000000')
    
    if not color_name:
        return jsonify({'error': 'Color name is required'}), 400
    
    # Check if color already exists
    colors_ref = db.collection('colors')
    existing = colors_ref.where('name', '==', color_name).get()
    if existing:
        return jsonify({'error': 'Color already exists'}), 400
    
    # Add new color
    color_data = {
        'name': color_name,
        'code': color_code,
        'created_at': datetime.now(),
        'created_by': session['user_id']
    }
    
    doc_ref = db.collection('colors').add(color_data)
    
    return jsonify({'success': True, 'id': doc_ref[1].id, 'name': color_name, 'code': color_code})

@app.route('/edit_color', methods=['POST'])
def edit_color():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('edit_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    color_id = data.get('id')
    new_name = data.get('name', '').strip()
    new_code = data.get('code', '#000000')
    
    if not color_id or not new_name:
        return jsonify({'error': 'Color ID and name are required'}), 400
    
    # Check if new name already exists (excluding current color)
    colors_ref = db.collection('colors')
    existing = colors_ref.where('name', '==', new_name).get()
    for doc in existing:
        if doc.id != color_id:
            return jsonify({'error': 'Color name already exists'}), 400
    
    # Update color
    color_ref = db.collection('colors').document(color_id)
    color_ref.update({'name': new_name, 'code': new_code})
    
    return jsonify({'success': True})

@app.route('/delete_color', methods=['POST'])
def delete_color():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('delete_products', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    color_id = data.get('id')
    
    if not color_id:
        return jsonify({'error': 'Color ID is required'}), 400
    
    # Get color name for logging
    color_ref = db.collection('colors').document(color_id)
    color_doc = color_ref.get()
    color_name = color_doc.to_dict().get('name', 'Unknown') if color_doc.exists else 'Unknown'
    
    # Delete color
    color_ref.delete()
    
    return jsonify({'success': True})

@app.route('/sales')
def sales():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('create_sales', False):
        flash('You do not have permission to create sales', 'error')
        return redirect(url_for('dashboard'))
    
    # Get products, categories, sizes, and colors for the form
    products_ref = db.collection('products')
    products = list(products_ref.stream())
    
    categories_ref = db.collection('categories')
    categories = list(categories_ref.stream())
    
    sizes_ref = db.collection('sizes')
    sizes = list(sizes_ref.stream())
    
    colors_ref = db.collection('colors')
    colors = list(colors_ref.stream())
    
    return render_template('sales.html', 
                         products=products, 
                         categories=categories, 
                         sizes=sizes, 
                         colors=colors)

@app.route('/create_sale', methods=['POST'])
def create_sale():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('create_sales', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    
    # Create or find customer
    customer_name = data.get('customer_name', '').strip()
    customer_phone = data.get('customer_phone', '').strip()
    customer_address = data.get('customer_address', '').strip()
    
    if not customer_name or not customer_phone:
        return jsonify({'error': 'Customer name and phone are required'}), 400
    
    # Check if customer exists
    customers_ref = db.collection('customers')
    existing_customer = customers_ref.where('phone', '==', customer_phone).get()
    
    if existing_customer:
        customer_id = existing_customer[0].id
        customer_data = existing_customer[0].to_dict()
    else:
        # Create new customer
        customer_data = {
            'name': customer_name,
            'phone': customer_phone,
            'address': customer_address,
            'created_at': datetime.now(),
            'created_by': session['user_id'],
            'created_by_name': session.get('username', 'Unknown User')
        }
        customer_id = db.collection('customers').add(customer_data)[1].id
    
    # Create sale order
    sale_data = {
        'customer_id': customer_id,
        'customer_name': customer_name,
        'customer_phone': customer_phone,
        'customer_address': customer_address,
        'product_id': data.get('product_id'),
        'product_name': data.get('product_name'),
        'category': data.get('category'),
        'size': data.get('size'),
        'color': data.get('color'),
        'quantity': int(data.get('quantity', 1)),
        'unit_price': float(data.get('unit_price', 0)),
        'total_price': float(data.get('total_price', 0)),
        'sale_date': get_bd_time(),
        'created_by': session['user_id'],
        'created_by_name': session.get('username', 'Unknown User'),
        'status': 'completed'
    }
    
    # Add sale to database
    sale_id = db.collection('sales').add(sale_data)[1].id
    
    # Update product quantity
    if data.get('product_id'):
        product_ref = db.collection('products').document(data.get('product_id'))
        product_doc = product_ref.get()
        if product_doc.exists:
            current_quantity = product_doc.to_dict().get('quantity', 0)
            new_quantity = max(0, current_quantity - int(data.get('quantity', 1)))
            product_ref.update({'quantity': new_quantity})
    
    # Log activity
    activity_data = {
        'action': 'Sale Created',
        'details': f"Sale created for {customer_name}: {data.get('product_name')} x{data.get('quantity', 1)}",
        'user_id': session['user_id'],
        'username': session['username'],
        'timestamp': datetime.now()
    }
    db.collection('activities').add(activity_data)
    
    return jsonify({'success': True, 'sale_id': sale_id, 'customer_id': customer_id})

@app.route('/create_cart_sale', methods=['POST'])
def create_cart_sale():
    """Create a sale with multiple items from cart"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('create_sales', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    
    # Create or find customer
    customer_name = data.get('customer_name', '').strip()
    customer_phone = data.get('customer_phone', '').strip()
    customer_address = data.get('customer_address', '').strip()
    order_note = data.get('order_note', '').strip()
    delivery_option = data.get('delivery_option', 'no_delivery')
    delivery_charge = float(data.get('delivery_charge', 0))
    advance_payment = float(data.get('advance_payment', 0))
    items = data.get('items', [])
    subtotal = data.get('subtotal', 0)
    order_total = data.get('order_total', 0)
    
    # Calculate remaining amount on backend to ensure accuracy
    grand_total = subtotal + delivery_charge
    remaining_amount = max(0, grand_total - advance_payment)
    
    if not customer_name or not customer_phone:
        return jsonify({'error': 'Customer name and phone are required'}), 400
    
    if not items or len(items) == 0:
        return jsonify({'error': 'Cart is empty'}), 400
    
    try:
        # Check if customer exists
        customers_ref = db.collection('customers')
        existing_customer = customers_ref.where('phone', '==', customer_phone).get()
        
        if existing_customer:
            customer_id = existing_customer[0].id
            customer_data = existing_customer[0].to_dict()
        else:
            # Create new customer
            customer_data = {
                'name': customer_name,
                'phone': customer_phone,
                'address': customer_address,
                'created_at': datetime.now(),
                'created_by': session['user_id'],
                'created_by_name': session.get('username', 'Unknown User')
            }
            customer_id = db.collection('customers').add(customer_data)[1].id
        
        # Generate order ID
        order_id = f"ORDER{get_bd_time().strftime('%Y%m%d%H%M%S')}"
        
        # Create sales for each item in the cart
        sale_ids = []
        for item in items:
            sale_data = {
                'order_id': order_id,
                'customer_id': customer_id,
                'customer_name': customer_name,
                'customer_phone': customer_phone,
                'customer_address': customer_address,
                'order_note': order_note,
                'delivery_option': delivery_option,
                'delivery_charge': delivery_charge,
                'advance_payment': advance_payment,
                'remaining_amount': remaining_amount,
                'subtotal': float(subtotal),
                'product_id': item.get('product_id'),
                'product_name': item.get('product_name'),
                'category': item.get('category'),
                'size': item.get('size'),
                'color': item.get('color'),
                'quantity': int(item.get('quantity', 1)),
                'unit_price': float(item.get('unit_price', 0)),
                'total_price': float(item.get('item_total', 0)),
                'sale_date': get_bd_time(),
                'created_by': session['user_id'],
                'created_by_name': session.get('username', 'Unknown User'),
                'status': 'completed',
                'order_status': 'pending',  # pending, delivered, emergency, returned, deleted
                'status_updated_at': get_bd_time(),
                'status_updated_by': session['user_id']
            }
            
            # Add sale to database
            sale_id = db.collection('sales').add(sale_data)[1].id
            sale_ids.append(sale_id)
            
            # Update product quantity if product_id exists
            if item.get('product_id'):
                product_ref = db.collection('products').document(item.get('product_id'))
                product_doc = product_ref.get()
                if product_doc.exists:
                    current_quantity = product_doc.to_dict().get('quantity', 0)
                    new_quantity = max(0, current_quantity - int(item.get('quantity', 1)))
                    product_ref.update({'quantity': new_quantity})
        
        # Log activity
        delivery_text = f" (Delivery: {delivery_option.replace('_', ' ').title()})" if delivery_charge > 0 else " (Pickup)"
        note_text = f" [Note: {order_note[:50]}...]" if order_note and len(order_note) > 50 else f" [Note: {order_note}]" if order_note else ""
        advance_text = f", Advance: ৳{advance_payment:.2f}, Remaining: ৳{remaining_amount:.2f}" if advance_payment > 0 else ""
        activity_data = {
            'action': 'Multi-Item Sale Created',
            'details': f"Order {order_id}: {len(items)} items for {customer_name} - Subtotal: ৳{subtotal:.2f}, Delivery: ৳{delivery_charge:.2f}, Total: ৳{order_total:.2f}{advance_text}{delivery_text}{note_text}",
            'user_id': session['user_id'],
            'username': session['username'],
            'timestamp': datetime.now()
        }
        db.collection('activities').add(activity_data)
        
        return jsonify({
            'success': True, 
            'order_id': order_id,
            'customer_id': customer_id,
            'sale_ids': sale_ids,
            'total_items': len(items),
            'order_total': order_total
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/customer_history/<search_term>')
def customer_history(search_term):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    # Search for customer in sales records directly
    sales_ref = db.collection('sales')
    
    # Try to find by phone number first
    phone_query = sales_ref.where('customer_phone', '==', search_term).limit(1).stream()
    customer_data = None
    
    for sale in phone_query:
        sale_data = sale.to_dict()
        customer_data = {
            'name': sale_data.get('customer_name', ''),
            'phone': sale_data.get('customer_phone', ''),
            'address': sale_data.get('customer_address', '')
        }
        break
    
    # If not found by phone, try by name
    if not customer_data:
        name_query = sales_ref.where('customer_name', '==', search_term).limit(1).stream()
        for sale in name_query:
            sale_data = sale.to_dict()
            customer_data = {
                'name': sale_data.get('customer_name', ''),
                'phone': sale_data.get('customer_phone', ''),
                'address': sale_data.get('customer_address', '')
            }
            break
    
    if not customer_data:
        return jsonify({'error': 'Customer not found'}), 404
    
    # Get customer's sales history using both phone and name
    customer_phone = customer_data['phone']
    customer_name = customer_data['name']
    
    # Query sales by phone number (primary) or name (fallback)
    if customer_phone:
        sales_history = sales_ref.where('customer_phone', '==', customer_phone).order_by('sale_date', direction=firestore.Query.DESCENDING).limit(10).stream()
    else:
        sales_history = sales_ref.where('customer_name', '==', customer_name).order_by('sale_date', direction=firestore.Query.DESCENDING).limit(10).stream()
        
        history = []
        for sale in sales_history:
            sale_data = sale.to_dict()
            sale_data['id'] = sale.id
            sale_data['sale_date'] = sale_data['sale_date'].strftime('%Y-%m-%d %H:%M') if sale_data.get('sale_date') else 'N/A'
        
        # Add item_status information if available
        sale_data['item_status'] = sale_data.get('item_status', 'sold')
        
        history.append(sale_data)
        
        return jsonify({
            'customer': customer_data,
            'history': history
        })

# Customer Management Routes
@app.route('/customers')
def customers():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    customers_ref = db.collection('customers')
    customers_docs = customers_ref.order_by('name').get()
    
    # Get all sales records to calculate order statistics
    sales_ref = db.collection('sales')
    sales_docs = sales_ref.get()
    
    # Create a dictionary to store sales data by customer phone
    sales_by_customer = {}
    for sale_doc in sales_docs:
        sale_data = sale_doc.to_dict()
        customer_phone = sale_data.get('customer_phone', '')
        customer_name = sale_data.get('customer_name', '')
        
        if customer_phone:
            if customer_phone not in sales_by_customer:
                sales_by_customer[customer_phone] = {
                    'total_orders': 0,
                    'total_spent': 0,
                    'last_order_date': None,
                    'customer_name': customer_name
                }
            
            sales_by_customer[customer_phone]['total_orders'] += 1
            sales_by_customer[customer_phone]['total_spent'] += sale_data.get('order_total', 0)
            
            # Update last order date
            sale_date = sale_data.get('sale_date')
            if sale_date:
                if not sales_by_customer[customer_phone]['last_order_date'] or sale_date > sales_by_customer[customer_phone]['last_order_date']:
                    sales_by_customer[customer_phone]['last_order_date'] = sale_date
    
    customers_list = []
    for doc in customers_docs:
        customer_data = doc.to_dict()
        customer_data['id'] = doc.id
        
        # Get sales statistics for this customer
        customer_phone = customer_data.get('phone', '')
        if customer_phone in sales_by_customer:
            sales_stats = sales_by_customer[customer_phone]
            customer_data['total_orders'] = sales_stats['total_orders']
            customer_data['total_spent'] = sales_stats['total_spent']
            customer_data['last_order_date'] = sales_stats['last_order_date']
        else:
            customer_data['total_orders'] = 0
            customer_data['total_spent'] = 0
            customer_data['last_order_date'] = None
        
        customers_list.append(customer_data)
    
    # Debug info available in development mode only
    if os.environ.get('DEBUG', 'False').lower() == 'true':
        print(f"DEBUG: Found {len(customers_list)} customers")
        for customer in customers_list:
            print(f"DEBUG: Customer - ID: {customer.get('id')}, Name: {customer.get('name')}, Phone: {customer.get('phone')}, Orders: {customer.get('total_orders')}, Spent: {customer.get('total_spent')}")
    
    return render_template('customers.html', customers=customers_list)

@app.route('/add_customer', methods=['GET', 'POST'])
def add_customer():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        data = request.get_json()
        
        # Check if customer with same phone already exists
        customers_ref = db.collection('customers')
        existing_customer = customers_ref.where('phone', '==', data['phone']).get()
        
        if existing_customer:
            return jsonify({'success': False, 'error': 'Customer with this phone number already exists'})
        
        # Create customer document
        customer_data = {
            'name': data['name'],
            'phone': data['phone'],
            'address': data.get('address', ''),
            'email': data.get('email', ''),
            'created_at': datetime.now(),
            'total_orders': 0,
            'total_spent': 0,
            'last_order_date': None
        }
        
        # Add to customers collection
        doc_ref = customers_ref.add(customer_data)
        
        return jsonify({'success': True, 'customer_id': doc_ref[1].id})
    
    return render_template('add_customer.html')

@app.route('/edit_customer/<customer_id>', methods=['GET', 'POST'])
def edit_customer(customer_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    customer_ref = db.collection('customers').document(customer_id)
    customer_doc = customer_ref.get()
    
    if not customer_doc.exists:
        return redirect(url_for('customers'))
    
    customer_data = customer_doc.to_dict()
    customer_data['id'] = customer_id
    
    if request.method == 'POST':
        data = request.get_json()
        
        # Check if phone number is being changed and if it conflicts
        if data['phone'] != customer_data['phone']:
            customers_ref = db.collection('customers')
            existing_customer = customers_ref.where('phone', '==', data['phone']).get()
            
            if existing_customer:
                return jsonify({'success': False, 'error': 'Customer with this phone number already exists'})
        
        # Update customer data
        update_data = {
            'name': data['name'],
            'phone': data['phone'],
            'address': data.get('address', ''),
            'email': data.get('email', ''),
            'updated_at': datetime.now()
        }
        
        customer_ref.update(update_data)
        
        return jsonify({'success': True})
    
    return render_template('edit_customer.html', customer=customer_data)

@app.route('/delete_customer/<customer_id>', methods=['POST'])
def delete_customer(customer_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'})
    
    customer_ref = db.collection('customers').document(customer_id)
    customer_doc = customer_ref.get()
    
    if not customer_doc.exists:
        return jsonify({'success': False, 'error': 'Customer not found'})
    
    customer_data = customer_doc.to_dict()
    
    # Check if customer has any sales (for informational purposes)
    sales_ref = db.collection('sales')
    sales_query = sales_ref.where('customer_phone', '==', customer_data['phone']).get()
    sales_count = len(sales_query)
    
    # Delete customer (sales records will remain intact)
    customer_ref.delete()
    
    # Return success with information about remaining sales records
    if sales_count > 0:
        return jsonify({
            'success': True, 
            'message': f'Customer deleted successfully. Note: {sales_count} sales records remain in the system.'
        })
    else:
        return jsonify({'success': True, 'message': 'Customer deleted successfully.'})

@app.route('/api/customers')
def api_customers():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    customers_ref = db.collection('customers')
    customers_docs = customers_ref.order_by('name').get()
    
    customers_list = []
    for doc in customers_docs:
        customer_data = doc.to_dict()
        customer_data['id'] = doc.id
        customers_list.append(customer_data)
    
    return jsonify(customers_list)


@app.route('/api/customer_analytics')
def customer_analytics():
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        # Get customer statistics
        customers_ref = db.collection('customers')
        customers_docs = customers_ref.get()
        
        total_customers = len(customers_docs)
        
        # Calculate analytics
        total_orders = 0
        total_revenue = 0
        customers_with_orders = 0
        top_customers = []
        
        for doc in customers_docs:
            customer_data = doc.to_dict()
            customer_orders = customer_data.get('total_orders', 0)
            customer_spent = customer_data.get('total_spent', 0)
            
            if customer_orders > 0:
                customers_with_orders += 1
                total_orders += customer_orders
                total_revenue += customer_spent
                
                top_customers.append({
                    'name': customer_data.get('name', ''),
                    'phone': customer_data.get('phone', ''),
                    'orders': customer_orders,
                    'spent': customer_spent
                })
        
        # Sort top customers by total spent
        top_customers.sort(key=lambda x: x['spent'], reverse=True)
        top_customers = top_customers[:10]  # Top 10 customers
        
        # Calculate averages
        avg_orders_per_customer = total_orders / customers_with_orders if customers_with_orders > 0 else 0
        avg_spent_per_customer = total_revenue / customers_with_orders if customers_with_orders > 0 else 0
        
        analytics = {
            'total_customers': total_customers,
            'customers_with_orders': customers_with_orders,
            'total_orders': total_orders,
            'total_revenue': total_revenue,
            'avg_orders_per_customer': round(avg_orders_per_customer, 2),
            'avg_spent_per_customer': round(avg_spent_per_customer, 2),
            'top_customers': top_customers
        }
        
        return jsonify(analytics)
        
    except Exception as e:
        print(f"Error getting customer analytics: {str(e)}")
        return jsonify({'error': 'Failed to get analytics'}), 500

# Sales-Integrated Customer Management API
@app.route('/api/customer_lookup')
def customer_lookup():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    search_term = request.args.get('q', '').strip()
    if not search_term:
        return jsonify({'customers': []})
    
    try:
        # Search in customers collection first
        customers_ref = db.collection('customers')
        customers_docs = customers_ref.get()
        
        matching_customers = []
        for doc in customers_docs:
            customer_data = doc.to_dict()
            customer_data['id'] = doc.id
            
            # Check if search term matches name or phone
            name_match = search_term.lower() in customer_data.get('name', '').lower()
            phone_match = search_term in customer_data.get('phone', '')
            
            if name_match or phone_match:
                matching_customers.append({
                    'id': customer_data['id'],
                    'name': customer_data.get('name', ''),
                    'phone': customer_data.get('phone', ''),
                    'address': customer_data.get('address', ''),
                    'email': customer_data.get('email', ''),
                    'total_orders': customer_data.get('total_orders', 0),
                    'total_spent': customer_data.get('total_spent', 0),
                    'last_order_date': customer_data.get('last_order_date', ''),
                    'source': 'customers_db'
                })
        
        # If no matches in customers DB, search in sales records
        if not matching_customers:
            sales_ref = db.collection('sales')
            sales_docs = sales_ref.get()
            
            unique_customers = {}
            for doc in sales_docs:
                sale_data = doc.to_dict()
                customer_name = sale_data.get('customer_name', '').strip()
                customer_phone = sale_data.get('customer_phone', '').strip()
                
                if not customer_name and not customer_phone:
                    continue
                
                # Check if search term matches
                name_match = search_term.lower() in customer_name.lower()
                phone_match = search_term in customer_phone
                
                if name_match or phone_match:
                    # Use phone as unique identifier, fallback to name
                    key = customer_phone if customer_phone else customer_name
                    
                    if key not in unique_customers:
                        unique_customers[key] = {
                            'name': customer_name,
                            'phone': customer_phone,
                            'address': sale_data.get('customer_address', ''),
                            'total_orders': 0,
                            'total_spent': 0,
                            'last_order_date': '',
                            'source': 'sales_records'
                        }
                    
                    # Count orders and calculate totals
                    unique_customers[key]['total_orders'] += 1
                    unique_customers[key]['total_spent'] += sale_data.get('order_total', 0)
                    
                    # Track last order date
                    sale_date = sale_data.get('sale_date', '')
                    if sale_date and (not unique_customers[key]['last_order_date'] or sale_date > unique_customers[key]['last_order_date']):
                        unique_customers[key]['last_order_date'] = sale_date
            
            # Convert to list
            for key, customer in unique_customers.items():
                matching_customers.append({
                    'id': f"sales_{key}",
                    'name': customer['name'],
                    'phone': customer['phone'],
                    'address': customer['address'],
                    'email': '',
                    'total_orders': customer['total_orders'],
                    'total_spent': customer['total_spent'],
                    'last_order_date': customer['last_order_date'],
                    'source': customer['source']
                })
        
        # Limit results to 10
        matching_customers = matching_customers[:10]
        
        return jsonify({'customers': matching_customers})
        
    except Exception as e:
        print(f"Error in customer lookup: {e}")
        return jsonify({'error': 'Failed to search customers'}), 500

@app.route('/api/customer_details/<customer_id>')
def customer_details(customer_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        if customer_id.startswith('sales_'):
            # Extract key from sales ID
            key = customer_id.replace('sales_', '')
            
            # Get customer data from sales records
            sales_ref = db.collection('sales')
            sales_docs = sales_ref.get()
            
            customer_data = None
            total_orders = 0
            total_spent = 0
            last_order_date = ''
            
            for doc in sales_docs:
                sale_data = doc.to_dict()
                customer_name = sale_data.get('customer_name', '').strip()
                customer_phone = sale_data.get('customer_phone', '').strip()
                
                # Check if this matches our key
                key_match = (key == customer_phone) or (key == customer_name)
                
                if key_match:
                    if not customer_data:
                        customer_data = {
                            'name': customer_name,
                            'phone': customer_phone,
                            'address': sale_data.get('customer_address', ''),
                            'email': ''
                        }
                    
                    total_orders += 1
                    total_spent += sale_data.get('order_total', 0)
                    
                    sale_date = sale_data.get('sale_date', '')
                    if sale_date and (not last_order_date or sale_date > last_order_date):
                        last_order_date = sale_date
            
            if customer_data:
                customer_data.update({
                    'total_orders': total_orders,
                    'total_spent': total_spent,
                    'last_order_date': last_order_date
                })
                
                return jsonify({'customer': customer_data})
            else:
                return jsonify({'error': 'Customer not found'}), 404
        else:
            # Get from customers collection
            customer_doc = db.collection('customers').document(customer_id).get()
            
            if customer_doc.exists:
                customer_data = customer_doc.to_dict()
                customer_data['id'] = customer_doc.id
                return jsonify({'customer': customer_data})
            else:
                return jsonify({'error': 'Customer not found'}), 404
                
    except Exception as e:
        print(f"Error fetching customer details: {e}")
        return jsonify({'error': 'Failed to fetch customer details'}), 500

# Enhanced Customer Dashboard APIs
@app.route('/api/customer_orders/<customer_id>')
def customer_orders(customer_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        # Get customer details first
        customer_doc = db.collection('customers').document(customer_id).get()
        if not customer_doc.exists:
            return jsonify({'error': 'Customer not found'}), 404
        
        customer_data = customer_doc.to_dict()
        customer_name = customer_data.get('name', '')
        customer_phone = customer_data.get('phone', '')
        
        # Get all orders for this customer
        sales_ref = db.collection('sales')
        sales_docs = sales_ref.get()
        
        orders = []
        for doc in sales_docs:
            sale_data = doc.to_dict()
            
            # Match by name and phone
            name_match = sale_data.get('customer_name', '').strip() == customer_name
            phone_match = sale_data.get('customer_phone', '').strip() == customer_phone
            
            if name_match and phone_match:
                order_info = {
                    'order_id': sale_data.get('order_id', ''),
                    'sale_date': sale_data.get('sale_date', ''),
                    'order_total': sale_data.get('order_total', 0),
                    'delivery_option': sale_data.get('delivery_option', ''),
                    'order_status': sale_data.get('order_status', 'pending'),
                    'order_note': sale_data.get('order_note', ''),
                    'items': []
                }
                
                # Get order items
                order_items = sale_data.get('order_items', [])
                for item in order_items:
                    order_info['items'].append({
                        'product_name': item.get('product_name', ''),
                        'category': item.get('category', ''),
                        'size': item.get('size', ''),
                        'color': item.get('color', ''),
                        'quantity': item.get('quantity', 0),
                        'unit_price': item.get('unit_price', 0),
                        'total_price': item.get('total_price', 0),
                        'item_status': item.get('item_status', 'sold')
                    })
                
                orders.append(order_info)
        
        # Sort orders by date (newest first)
        orders.sort(key=lambda x: x['sale_date'], reverse=True)
        
        return jsonify({
            'customer': customer_data,
            'orders': orders,
            'total_orders': len(orders)
        })
        
    except Exception as e:
        print(f"Error fetching customer orders: {e}")
        return jsonify({'error': 'Failed to fetch customer orders'}), 500

@app.route('/api/top_customers')
@login_required
def top_customers():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        # Get all customers
        customers_ref = db.collection('customers')
        customers_docs = customers_ref.get()
        
        customers_with_stats = []
        
        for doc in customers_docs:
            customer_data = doc.to_dict()
            customer_data['id'] = doc.id
            
            # Get order statistics from sales records
            customer_name = customer_data.get('name', '')
            customer_phone = customer_data.get('phone', '')
            
            sales_ref = db.collection('sales')
            sales_docs = sales_ref.get()
            
            total_orders = 0
            total_spent = 0
            last_order_date = ''
            
            for sale_doc in sales_docs:
                sale_data = sale_doc.to_dict()
                
                # Match by name and phone
                name_match = sale_data.get('customer_name', '').strip() == customer_name
                phone_match = sale_data.get('customer_phone', '').strip() == customer_phone
                
                if name_match and phone_match:
                    total_orders += 1
                    total_spent += sale_data.get('order_total', 0)
                    
                    sale_date = sale_data.get('sale_date', '')
                    if sale_date and (not last_order_date or sale_date > last_order_date):
                        last_order_date = sale_date
            
            # Only include customers with orders
            if total_orders > 0:
                customer_data.update({
                    'total_orders': total_orders,
                    'total_spent': total_spent,
                    'last_order_date': last_order_date,
                    'avg_order_value': total_spent / total_orders if total_orders > 0 else 0
                })
                customers_with_stats.append(customer_data)
        
        # Sort by total orders (descending)
        customers_with_stats.sort(key=lambda x: x['total_orders'], reverse=True)
        
        # Return top 10 customers
        top_customers = customers_with_stats[:10]
        
        return jsonify({
            'top_customers': top_customers,
            'total_customers_with_orders': len(customers_with_stats)
        })
        
    except Exception as e:
        print(f"Error fetching top customers: {e}")
        return jsonify({'error': 'Failed to fetch top customers'}), 500

@app.route('/export_customers_excel')
def export_customers_excel():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    try:
        # Get all customers
        customers_ref = db.collection('customers')
        customers_docs = customers_ref.get()
        
        customers_data = []
        
        for doc in customers_docs:
            customer_data = doc.to_dict()
            customer_data['id'] = doc.id
            
            # Get order statistics from sales records
            customer_name = customer_data.get('name', '')
            customer_phone = customer_data.get('phone', '')
            
            sales_ref = db.collection('sales')
            sales_docs = sales_ref.get()
            
            total_orders = 0
            total_spent = 0
            last_order_date = ''
            
            for sale_doc in sales_docs:
                sale_data = sale_doc.to_dict()
                
                # Match by name and phone
                name_match = sale_data.get('customer_name', '').strip() == customer_name
                phone_match = sale_data.get('customer_phone', '').strip() == customer_phone
                
                if name_match and phone_match:
                    total_orders += 1
                    total_spent += sale_data.get('order_total', 0)
                    
                    sale_date = sale_data.get('sale_date', '')
                    if sale_date and (not last_order_date or sale_date > last_order_date):
                        last_order_date = sale_date
            
            # Prepare customer data for Excel
            excel_row = {
                'Customer ID': customer_data.get('id', ''),
                'Name': customer_data.get('name', ''),
                'Phone': customer_data.get('phone', ''),
                'Email': customer_data.get('email', ''),
                'Address': customer_data.get('address', ''),
                'Total Orders': total_orders,
                'Total Spent': total_spent,
                'Average Order Value': total_spent / total_orders if total_orders > 0 else 0,
                'Last Order Date': last_order_date,
                'Customer Since': customer_data.get('created_at', ''),
                'Status': 'Active' if total_orders > 0 else 'Inactive'
            }
            
            customers_data.append(excel_row)
        
        # Sort by total orders (descending)
        customers_data.sort(key=lambda x: x['Total Orders'], reverse=True)
        
        # Create Excel file
        output = BytesIO()
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Customers Report"
        
        # Add headers
        headers = list(customers_data[0].keys()) if customers_data else []
        for col, header in enumerate(headers, 1):
            cell = worksheet.cell(row=1, column=col, value=header)
            cell.font = Font(bold=True)
            cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
            cell.font = Font(color="FFFFFF", bold=True)
        
        # Add data
        for row, customer in enumerate(customers_data, 2):
            for col, value in enumerate(customer.values(), 1):
                worksheet.cell(row=row, column=col, value=value)
        
        # Auto-adjust column widths
        for column in worksheet.columns:
            max_length = 0
            column_letter = column[0].column_letter
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            worksheet.column_dimensions[column_letter].width = adjusted_width
        
        # Add summary sheet
        summary_sheet = workbook.create_sheet("Summary")
        summary_data = [
            ["Customer Analytics Summary", ""],
            ["", ""],
            ["Total Customers", len(customers_data)],
            ["Active Customers", len([c for c in customers_data if c['Total Orders'] > 0])],
            ["Inactive Customers", len([c for c in customers_data if c['Total Orders'] == 0])],
            ["Total Revenue", sum(c['Total Spent'] for c in customers_data)],
            ["Average Order Value", sum(c['Average Order Value'] for c in customers_data) / len(customers_data) if customers_data else 0],
            ["", ""],
            ["Top 5 Customers by Orders", ""],
        ]
        
        # Add top 5 customers
        top_5 = sorted(customers_data, key=lambda x: x['Total Orders'], reverse=True)[:5]
        for i, customer in enumerate(top_5, 1):
            summary_data.append([f"{i}. {customer['Name']}", f"{customer['Total Orders']} orders, ৳{customer['Total Spent']:.2f}"])
        
        for row, data in enumerate(summary_data, 1):
            for col, value in enumerate(data, 1):
                cell = summary_sheet.cell(row=row, column=col, value=value)
                if row == 1:  # Title
                    cell.font = Font(bold=True, size=14)
                elif row <= 8:  # Summary stats
                    cell.font = Font(bold=True)
        
        workbook.save(output)
        output.seek(0)
        
        # Create response
        response = make_response(output.getvalue())
        response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        response.headers['Content-Disposition'] = f'attachment; filename=customers_report_{datetime.now().strftime("%Y%m%d_%H%M%S")}.xlsx'
        
        return response
        
    except Exception as e:
        print(f"Error exporting customers Excel: {e}")
        return jsonify({'error': 'Failed to export customers data'}), 500

@app.route('/migrate_customers', methods=['POST'])
def migrate_customers():
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'})
    
    try:
        # Get all sales records
        sales_ref = db.collection('sales')
        sales_docs = sales_ref.get()
        
        customers_ref = db.collection('customers')
        migrated_count = 0
        skipped_count = 0
        
        # Track processed phone numbers to avoid duplicates
        processed_phones = set()
        
        for sale_doc in sales_docs:
            sale_data = sale_doc.to_dict()
            customer_phone = sale_data.get('customer_phone', '').strip()
            customer_name = sale_data.get('customer_name', '').strip()
            
            if not customer_phone or not customer_name:
                continue
            
            # Skip if already processed this phone number
            if customer_phone in processed_phones:
                continue
            
            # Check if customer already exists
            existing_customer = customers_ref.where('phone', '==', customer_phone).get()
            if existing_customer:
                processed_phones.add(customer_phone)
                skipped_count += 1
                continue
            
            # Create customer record
            customer_data = {
                'name': customer_name,
                'phone': customer_phone,
                'address': sale_data.get('customer_address', ''),
                'email': '',
                'created_at': datetime.now(),
                'total_orders': 0,
                'total_spent': 0,
                'last_order_date': None
            }
            
            # Calculate customer statistics from sales
            customer_sales = sales_ref.where('customer_phone', '==', customer_phone).get()
            total_orders = len(customer_sales)
            total_spent = 0
            last_order_date = None
            
            for customer_sale in customer_sales:
                sale_info = customer_sale.to_dict()
                # Only count non-returned items
                if sale_info.get('item_status', 'sold') != 'returned':
                    total_spent += sale_info.get('total_price', 0)
                
                # Track last order date
                sale_date = sale_info.get('sale_date')
                if sale_date and (not last_order_date or sale_date > last_order_date):
                    last_order_date = sale_date
            
            # Update customer data with calculated statistics
            customer_data['total_orders'] = total_orders
            customer_data['total_spent'] = total_spent
            customer_data['last_order_date'] = last_order_date
            
            # Add customer to database
            customers_ref.add(customer_data)
            processed_phones.add(customer_phone)
            migrated_count += 1
        
        return jsonify({
            'success': True,
            'migrated_count': migrated_count,
            'skipped_count': skipped_count,
            'message': f'Successfully migrated {migrated_count} customers. Skipped {skipped_count} existing customers.'
        })
        
    except Exception as e:
        print(f"Error migrating customers: {str(e)}")
        return jsonify({'success': False, 'error': 'Failed to migrate customers'}), 500

@app.route('/update_item_status', methods=['POST'])
def update_item_status():
    """Update individual item status (return/unreturn)"""
    try:
        data = request.get_json()
        sale_id = data.get('sale_id')
        new_status = data.get('status')  # 'returned' or 'sold'
        
        if not sale_id or not new_status:
            return jsonify({'success': False, 'error': 'Missing required fields'}), 400
        
        # Get the sale record
        sale_ref = db.collection('sales').document(sale_id)
        sale_doc = sale_ref.get()
        
        if not sale_doc.exists:
            return jsonify({'success': False, 'error': 'Sale record not found'}), 404
        
        sale_data = sale_doc.to_dict()
        
        # Update the item status
        sale_ref.update({
            'item_status': new_status,
            'item_status_updated_at': datetime.now(),
            'item_status_updated_by': session.get('username', 'admin')
        })
        
        # Handle inventory restoration for returned items
        if new_status == 'returned':
            # Restore inventory
            product_id = sale_data.get('product_id')
            size = sale_data.get('size')
            color = sale_data.get('color')
            quantity = sale_data.get('quantity', 0)
            
            if product_id:
                # Get current inventory
                product_ref = db.collection('products').document(product_id)
                product_doc = product_ref.get()
                
                if product_doc.exists:
                    product_data = product_doc.to_dict()
                    current_stock = product_data.get('stock', 0)
                    
                    # Restore the returned quantity
                    new_stock = current_stock + quantity
                    product_ref.update({'stock': new_stock})
                    
                    # Log inventory activity
                    db.collection('activities').add({
                        'type': 'inventory_restored',
                        'product_id': product_id,
                        'product_name': product_data.get('name', ''),
                        'quantity': quantity,
                        'reason': 'Item returned',
                        'previous_stock': current_stock,
                        'new_stock': new_stock,
                        'timestamp': datetime.now(),
                        'user': session.get('username', 'admin')
                    })
        
        # Handle inventory deduction for unreturned items
        elif new_status == 'sold':
            # Deduct inventory (reverse the restoration)
            product_id = sale_data.get('product_id')
            size = sale_data.get('size')
            color = sale_data.get('color')
            quantity = sale_data.get('quantity', 0)
            
            if product_id:
                # Get current inventory
                product_ref = db.collection('products').document(product_id)
                product_doc = product_ref.get()
                
                if product_doc.exists:
                    product_data = product_doc.to_dict()
                    current_stock = product_data.get('stock', 0)
                    
                    # Deduct the quantity (ensure stock doesn't go negative)
                    new_stock = max(0, current_stock - quantity)
                    product_ref.update({'stock': new_stock})
                    
                    # Log inventory activity
                    db.collection('activities').add({
                        'type': 'inventory_deducted',
                        'product_id': product_id,
                        'product_name': product_data.get('name', ''),
                        'quantity': quantity,
                        'reason': 'Item unreturned',
                        'previous_stock': current_stock,
                        'new_stock': new_stock,
                        'timestamp': datetime.now(),
                        'user': session.get('username', 'admin')
                    })
        
        # Log the status change
        db.collection('activities').add({
            'type': 'item_status_changed',
            'sale_id': sale_id,
            'order_id': sale_data.get('order_id', ''),
            'product_name': sale_data.get('product_name', ''),
            'previous_status': sale_data.get('item_status', 'sold'),
            'new_status': new_status,
            'timestamp': datetime.now(),
            'user': session.get('username', 'admin')
        })
        
        return jsonify({
            'success': True,
            'message': f'Item status updated to {new_status}',
            'sale_id': sale_id
        })
        
    except Exception as e:
        print(f"Error in update_item_status: {str(e)}")
        return jsonify({'success': False, 'error': str(e)}), 500

def update_dashboard_analytics_after_deletion(deleted_sales):
    """Update dashboard analytics after order deletion"""
    try:
        from datetime import datetime, timedelta
        
        # Calculate total amount that was deleted
        total_deleted_amount = 0
        for sale in deleted_sales:
            sale_data = sale.to_dict()
            total_deleted_amount += sale_data.get('total_price', 0)
        
        # Get the date of the deleted sales (use first sale's date as reference)
        if deleted_sales:
            first_sale_data = deleted_sales[0].to_dict()
            sale_date = None
            
            # Try different date fields
            if 'sale_date' in first_sale_data:
                sale_date = first_sale_data['sale_date']
            elif 'created_at' in first_sale_data:
                sale_date = first_sale_data['created_at']
            elif 'order_id' in first_sale_data:
                # Extract date from order_id (format: ORDER20251009150400)
                order_id = first_sale_data['order_id']
                if order_id.startswith('ORDER') and len(order_id) >= 14:
                    date_str = order_id[5:13]  # Extract YYYYMMDD
                    try:
                        sale_date = datetime.strptime(date_str, '%Y%m%d').date()
                    except:
                        sale_date = datetime.now().date()
            
            if not sale_date:
                sale_date = datetime.now().date()
            
            # Update daily sales analytics
            daily_sales_ref = db.collection('daily_sales')
            daily_query = daily_sales_ref.where('date', '==', sale_date).get()
            
            if daily_query:
                for daily_doc in daily_query:
                    daily_data = daily_doc.to_dict()
                    current_total = daily_data.get('total_amount', 0)
                    new_total = max(0, current_total - total_deleted_amount)  # Ensure non-negative
                    
                    # Update the daily sales record
                    daily_sales_ref.document(daily_doc.id).update({
                        'total_amount': new_total,
                        'updated_at': datetime.now()
                    })
            
            # Update monthly sales analytics
            month_start = datetime(sale_date.year, sale_date.month, 1).date()
            monthly_sales_ref = db.collection('monthly_sales')
            monthly_query = monthly_sales_ref.where('month_start', '==', month_start).get()
            
            if monthly_query:
                for monthly_doc in monthly_query:
                    monthly_data = monthly_doc.to_dict()
                    current_total = monthly_data.get('total_amount', 0)
                    new_total = max(0, current_total - total_deleted_amount)  # Ensure non-negative
                    
                    # Update the monthly sales record
                    monthly_sales_ref.document(monthly_doc.id).update({
                        'total_amount': new_total,
                        'updated_at': datetime.now()
                    })
            
            print(f"Dashboard analytics updated: Removed ৳{total_deleted_amount:.2f} from {sale_date}")
            
    except Exception as e:
        print(f"Error updating dashboard analytics after deletion: {str(e)}")

@app.route('/update_order_status', methods=['POST'])
def update_order_status():
    """Update order status (pending, delivered, emergency, returned, deleted)"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    order_id = data.get('order_id')
    new_status = data.get('status')  # delivered, emergency, returned, deleted
    
    if not order_id or not new_status:
        return jsonify({'error': 'Order ID and status are required'}), 400
    
    if new_status not in ['pending', 'delivered', 'emergency', 'returned', 'deleted']:
        return jsonify({'error': 'Invalid status'}), 400
    
    try:
        # OPTIMIZATION: Use batch write for better performance
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('order_id', '==', order_id))
        sales = list(sales_query.stream())
        
        if not sales:
            return jsonify({'error': 'Order not found'}), 404
        
        # Use batch write for atomic updates
        batch = db.batch()
        update_data = {
            'order_status': new_status,
            'status_updated_at': datetime.now(),
            'status_updated_by': session['user_id']
        }
        
        for sale in sales:
            sale_ref = db.collection('sales').document(sale.id)
            batch.update(sale_ref, update_data)
        
        # Commit all updates in one batch
        batch.commit()
        
        # If deleting order, perform comprehensive deletion
        if new_status == 'deleted':
            # Restore inventory quantities
            for sale in sales:
                sale_data = sale.to_dict()
                product_id = sale_data.get('product_id')
                quantity = sale_data.get('quantity', 0)
                
                if product_id and quantity > 0:
                    product_ref = db.collection('products').document(product_id)
                    product_doc = product_ref.get()
                    if product_doc.exists:
                        current_quantity = product_doc.to_dict().get('quantity', 0)
                        new_quantity = current_quantity + quantity
                        product_ref.update({'quantity': new_quantity})
            
            # Actually delete the sales records from database (not just mark as deleted)
            delete_batch = db.batch()
            for sale in sales:
                sale_ref = db.collection('sales').document(sale.id)
                delete_batch.delete(sale_ref)
            
            # Commit the deletion
            delete_batch.commit()
            
            # Update dashboard analytics by recalculating daily/monthly sales
            update_dashboard_analytics_after_deletion(sales)
            
            # Log comprehensive deletion activity
            activity_data = {
                'action': 'Order Completely Deleted',
                'details': f"Order {order_id} and all related records permanently deleted from system",
                'user_id': session['user_id'],
                'username': session['username'],
                'timestamp': datetime.now()
            }
            db.collection('activities').add(activity_data)
            
            return jsonify({
                'success': True,
                'message': f'Order {order_id} completely deleted from all systems. Dashboard analytics updated.',
                'deleted_count': len(sales)
            })
        
        # Log activity
        status_text = {
            'pending': 'Pending',
            'delivered': 'Delivered',
            'emergency': 'Emergency Delivery',
            'returned': 'Returned',
            'deleted': 'Deleted'
        }.get(new_status, new_status)
        
        activity_data = {
            'action': f'Order Status Updated to {status_text}',
            'details': f"Order {order_id} status changed to {status_text}",
            'user_id': session['user_id'],
            'username': session['username'],
            'timestamp': datetime.now()
        }
        db.collection('activities').add(activity_data)
        
        return jsonify({
            'success': True,
            'message': f'Order status updated to {status_text}',
            'updated_count': len(sales)
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/print_receipt/<order_id>')
def print_receipt(order_id):
    """Generate PDF receipt for an order"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        flash('You do not have permission to print receipts', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        # Get order data
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('order_id', '==', order_id))
        sales = list(sales_query.stream())
        
        if not sales:
            flash('Order not found', 'error')
            return redirect(url_for('sales_orders'))
        
        # OPTIMIZATION: Pre-fetch all categories, sizes, and colors in batch (same as sales_orders)
        categories_cache = {}
        sizes_cache = {}
        colors_cache = {}
        
        # Collect all unique IDs first
        all_category_ids = set()
        all_size_ids = set()
        all_color_ids = set()
        
        for sale in sales:
            sale_data = sale.to_dict()
            if sale_data.get('category'):
                all_category_ids.add(sale_data.get('category'))
            if sale_data.get('size'):
                all_size_ids.add(sale_data.get('size'))
            if sale_data.get('color'):
                all_color_ids.add(sale_data.get('color'))
        
        # Batch fetch categories
        if all_category_ids:
            categories_ref = db.collection('categories')
            for cat_id in all_category_ids:
                cat_doc = categories_ref.document(cat_id).get()
                if cat_doc.exists:
                    categories_cache[cat_id] = cat_doc.to_dict().get('name', '')
        
        # Batch fetch sizes
        if all_size_ids:
            sizes_ref = db.collection('sizes')
            for size_id in all_size_ids:
                size_doc = sizes_ref.document(size_id).get()
                if size_doc.exists:
                    sizes_cache[size_id] = size_doc.to_dict().get('name', '')
        
        # Batch fetch colors
        if all_color_ids:
            colors_ref = db.collection('colors')
            for color_id in all_color_ids:
                color_doc = colors_ref.document(color_id).get()
                if color_doc.exists:
                    colors_cache[color_id] = color_doc.to_dict().get('name', '')
        
        # Group sales by order_id (same as sales_orders route)
        orders = {}
        for sale in sales:
            sale_data = sale.to_dict()
            order_id_key = sale_data.get('order_id', f"single_{sale.id}")
            
            if order_id_key not in orders:
                orders[order_id_key] = {
                    'order_id': order_id_key,
                    'customer_name': sale_data.get('customer_name', 'Unknown'),
                    'customer_phone': sale_data.get('customer_phone', ''),
                    'customer_address': sale_data.get('customer_address', ''),
                    'order_note': sale_data.get('order_note', ''),
                    'delivery_option': sale_data.get('delivery_option', 'no_delivery'),
                    'delivery_charge': sale_data.get('delivery_charge', 0),
                    'advance_payment': sale_data.get('advance_payment', 0),
                    'remaining_amount': sale_data.get('remaining_amount', 0),
                    'subtotal': sale_data.get('subtotal', 0),
                    'sale_date': sale_data.get('sale_date'),
                    'order_status': sale_data.get('order_status', 'pending'),
                    'order_items': [],
                    'order_total': 0
                }
            
            # Get resolved names for size and color
            category_name = categories_cache.get(sale_data.get('category'), '')
            size_name = sizes_cache.get(sale_data.get('size'), '')
            color_name = colors_cache.get(sale_data.get('color'), '')
            
            # Add item to order with resolved names
            orders[order_id_key]['order_items'].append({
                'id': sale.id,
                'product_name': sale_data.get('product_name', 'Unknown'),
                'category_id': sale_data.get('category', ''),
                'category_name': category_name,
                'size_id': sale_data.get('size', ''),
                'size_name': size_name,
                'color_id': sale_data.get('color', ''),
                'color_name': color_name,
                'quantity': sale_data.get('quantity', 1),
                'unit_price': sale_data.get('unit_price', 0),
                'total_price': sale_data.get('total_price', 0)
            })
            
            # Update order total
            orders[order_id_key]['order_total'] += sale_data.get('total_price', 0)
        
        # Add delivery charge to order total
        for order_id_key, order_data in orders.items():
            order_data['order_total'] += order_data.get('delivery_charge', 0)
        
        order = orders[order_id]
        
        # Generate PDF (Professional Invoice Style on A4)
        buffer = BytesIO()
        # A4 page size: 210mm x 297mm (standard A4 paper)
        # 1mm = 2.834645669 points, so 210mm = 595.28pt, 297mm = 841.89pt
        doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=20, bottomMargin=20)
        
        # Styles
        styles = getSampleStyleSheet()
        # Enhanced styles for better receipt appearance
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=14,
            spaceAfter=12,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )
        
        subtitle_style = ParagraphStyle(
            'CustomSubtitle',
            parent=styles['Normal'],
            fontSize=8,
            spaceAfter=8,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#4a5568'),
            fontName='Helvetica'
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=9,
            spaceAfter=4,
            alignment=TA_LEFT,
            textColor=rl_colors.HexColor('#2d3748'),
            fontName='Helvetica-Bold'
        )
        
        normal_style = ParagraphStyle(
            'CustomNormal',
            parent=styles['Normal'],
            fontSize=7,
            spaceAfter=3,
            alignment=TA_LEFT,
            fontName='Helvetica'
        )
        
        small_style = ParagraphStyle(
            'CustomSmall',
            parent=styles['Normal'],
            fontSize=6,
            spaceAfter=2,
            alignment=TA_LEFT,
            fontName='Helvetica'
        )
        
        # Build PDF content - Professional Invoice Style
        story = []
        
        # Company Header
        story.append(Spacer(1, 5))
        story.append(Paragraph("THEO CLOTHING", ParagraphStyle(
            'CompanyName',
            parent=styles['Normal'],
            fontSize=16,
            spaceAfter=4,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        
        # Professional Separator
        story.append(Paragraph("━" * 40, ParagraphStyle(
            'Separator',
            parent=styles['Normal'],
            fontSize=6,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d')
        )))
        story.append(Spacer(1, 4))
        
        # Official Receipt Title
        story.append(Paragraph("OFFICIAL SALES RECEIPT", ParagraphStyle(
            'ReceiptTitle',
            parent=styles['Normal'],
            fontSize=11,
            spaceAfter=6,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        
        # Transaction and Customer Details Side by Side
        story.append(Paragraph("ORDER DETAILS", ParagraphStyle(
            'SectionTitle',
            parent=styles['Normal'],
            fontSize=10,
            spaceAfter=3,
            alignment=TA_LEFT,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        
        # Combined Transaction and Customer Info Table
        combined_data = [
            ['Order ID:', order['order_id'], 'Name:', order['customer_name']],
            ['Date:', order['sale_date'].strftime('%d/%m/%Y %I:%M %p') if hasattr(order['sale_date'], 'strftime') else str(order['sale_date']), 'Phone:', order['customer_phone']],
            ['', '', 'Address:', order['customer_address'] if order['customer_address'] else 'Not provided']
        ]
        
        combined_table = Table(combined_data, colWidths=[0.8*inch, 1.8*inch, 0.8*inch, 1.8*inch])
        combined_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),  # Transaction labels
            ('ALIGN', (1, 0), (1, -1), 'LEFT'),  # Transaction values
            ('ALIGN', (2, 0), (2, -1), 'LEFT'),  # Customer labels
            ('ALIGN', (3, 0), (3, -1), 'LEFT'),  # Customer values
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
            ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
            ('FONTNAME', (3, 0), (3, -1), 'Helvetica'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('LINEAFTER', (1, 0), (1, -1), 0.5, rl_colors.HexColor('#e2e8f0')),  # Vertical separator
        ]))
        story.append(combined_table)
        story.append(Spacer(1, 6))
        
        # Purchased Items Section
        story.append(Paragraph("PURCHASED ITEMS", ParagraphStyle(
            'SectionTitle',
            parent=styles['Normal'],
            fontSize=10,
            spaceAfter=3,
            alignment=TA_LEFT,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        
        # Product Details Table (Ultra Compact Style with Size/Color)
        items_data = [['Item', 'Size/Color', 'Qty', 'Price', 'Total']]
        for item in order['order_items']:
            # Ensure product_name exists
            product_name = item.get('product_name', 'Unknown Product')
            
            # Get size and color information
            size_name = item.get('size_name', 'N/A')
            color_name = item.get('color_name', 'N/A')
            size_color = f"{size_name}/{color_name}" if size_name != 'N/A' and color_name != 'N/A' else f"{size_name}{color_name}".replace('N/A', '')
            
            items_data.append([
                product_name,
                size_color,
                str(item['quantity']),
                f"৳{item['unit_price']:.0f}",
                f"৳{item['total_price']:.0f}"
            ])
        
        # Ultra compact table with borders (adjusted column widths for new column)
        items_table = Table(items_data, colWidths=[2.2*inch, 0.8*inch, 0.3*inch, 0.5*inch, 0.6*inch])
        items_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (-1, 0), 'CENTER'),  # Header row centered
            ('ALIGN', (0, 1), (0, -1), 'LEFT'),     # Product names left-aligned
            ('ALIGN', (1, 1), (-1, -1), 'CENTER'),  # Other columns centered
            ('VALIGN', (0, 1), (0, -1), 'TOP'),     # Vertical alignment top
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 3),
            ('TOPPADDING', (0, 0), (-1, 0), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 3),
            ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('FONTSIZE', (0, 1), (0, -1), 7),  # Font size for item names
            ('FONTNAME', (0, 1), (0, -1), 'Helvetica'),
            ('FONTNAME', (1, 1), (-1, -1), 'Helvetica'),
            ('LINEBELOW', (0, -1), (-1, -1), 0.5, rl_colors.HexColor('#1a365d')),
            ('LINEABOVE', (0, 0), (-1, 0), 0.5, rl_colors.HexColor('#1a365d')),
            ('LINELEFT', (0, 0), (0, -1), 0.5, rl_colors.HexColor('#1a365d')),
            ('LINERIGHT', (-1, 0), (-1, -1), 0.5, rl_colors.HexColor('#1a365d')),
            ('BACKGROUND', (0, 0), (-1, 0), rl_colors.HexColor('#f8fafc')),  # Header background
            ('GRID', (0, 0), (-1, -1), 0.3, rl_colors.HexColor('#e2e8f0')),  # Light grid lines
        ]))
        story.append(items_table)
        story.append(Spacer(1, 6))
        
        # Payment Summary Section
        story.append(Paragraph("PAYMENT SUMMARY", ParagraphStyle(
            'SectionTitle',
            parent=styles['Normal'],
            fontSize=10,
            spaceAfter=3,
            alignment=TA_LEFT,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        
        # Summary Totals (Ultra Compact Style)
        summary_data = [
            ['Product Total:', f"৳{order['subtotal']:.0f}"],
        ]
        if order['delivery_charge'] > 0:
            summary_data.append(['Delivery Charge:', f"৳{order['delivery_charge']:.0f}"])
        
        summary_data.append(['Grand Total:', f"৳{order['order_total']:.0f}"])
        
        if order['advance_payment'] > 0:
            summary_data.append(['Advance Payment:', f"৳{order['advance_payment']:.0f}"])
            summary_data.append(['Balance Due:', f"৳{order['remaining_amount']:.0f}"])
        
        summary_table = Table(summary_data, colWidths=[1.8*inch, 1.0*inch])
        summary_table.setStyle(TableStyle([
            ('ALIGN', (0, 0), (0, -1), 'LEFT'),
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('FONTNAME', (0, -2), (-1, -2), 'Helvetica-Bold'),  # Grand Total bold
            ('FONTSIZE', (0, -2), (-1, -2), 10),  # Grand Total larger
            ('LINEABOVE', (0, -2), (-1, -2), 0.5, rl_colors.HexColor('#1a365d')),  # Line above Grand Total
            ('LINEABOVE', (0, -1), (-1, -1), 0.5, rl_colors.HexColor('#1a365d')),  # Line above Balance Due
        ]))
        story.append(summary_table)
        story.append(Spacer(1, 6))
        
        # Special Instructions Section
        if order['order_note']:
            story.append(Paragraph("SPECIAL INSTRUCTIONS", ParagraphStyle(
                'SectionTitle',
                parent=styles['Normal'],
                fontSize=10,
                spaceAfter=3,
                alignment=TA_LEFT,
                textColor=rl_colors.HexColor('#1a365d'),
                fontName='Helvetica-Bold'
            )))
            
            # Notes in a bordered box
            notes_table = Table([[order['order_note']]], colWidths=[4.0*inch])
            notes_table.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
                ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (-1, -1), 7),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                ('LINEABOVE', (0, 0), (-1, 0), 0.5, rl_colors.HexColor('#1a365d')),
                ('LINEBELOW', (0, -1), (-1, -1), 0.5, rl_colors.HexColor('#1a365d')),
                ('LINELEFT', (0, 0), (0, -1), 0.5, rl_colors.HexColor('#1a365d')),
                ('LINERIGHT', (-1, 0), (-1, -1), 0.5, rl_colors.HexColor('#1a365d')),
                ('BACKGROUND', (0, 0), (-1, -1), rl_colors.HexColor('#f8fafc')),
            ]))
            story.append(notes_table)
            story.append(Spacer(1, 6))
        
        # Ultra Compact Footer
        story.append(Spacer(1, 6))
        story.append(Paragraph("━" * 40, ParagraphStyle(
            'Separator',
            parent=styles['Normal'],
            fontSize=6,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d')
        )))
        story.append(Spacer(1, 3))
        story.append(Paragraph("Thank you for choosing THEO CLOTHING", ParagraphStyle(
            'FooterThanks',
            parent=styles['Normal'],
            fontSize=10,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#1a365d'),
            fontName='Helvetica-Bold'
        )))
        story.append(Paragraph("Your style, our passion", ParagraphStyle(
            'FooterTagline',
            parent=styles['Normal'],
            fontSize=8,
            alignment=TA_CENTER,
            textColor=rl_colors.HexColor('#4a5568'),
            fontName='Helvetica'
        )))
        
        # Build PDF
        doc.build(story)
        buffer.seek(0)
        
        # Log activity
        activity_data = {
            'action': 'Receipt Printed',
            'details': f"Receipt printed for order {order_id}",
            'user_id': session['user_id'],
            'username': session['username'],
            'timestamp': datetime.now()
        }
        db.collection('activities').add(activity_data)
        
        return send_file(
            buffer,
            as_attachment=True,
            download_name=f"receipt_{order_id}.pdf",
            mimetype='application/pdf'
        )
        
    except Exception as e:
        print(f"PDF Generation Error: {str(e)}")  # Debug logging
        return jsonify({'error': f'Error generating receipt: {str(e)}'}), 500

@app.route('/edit_order/<order_id>')
def edit_order(order_id):
    """Display order editing form"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        flash('You do not have permission to edit orders', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        # Get order data
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('order_id', '==', order_id))
        sales = list(sales_query.stream())
        
        if not sales:
            flash('Order not found', 'error')
            return redirect(url_for('sales_orders'))
        
        # Group sales by order_id (same as sales_orders route)
        orders = {}
        for sale in sales:
            sale_data = sale.to_dict()
            order_id_key = sale_data.get('order_id', f"single_{sale.id}")
            
            if order_id_key not in orders:
                orders[order_id_key] = {
                    'order_id': order_id_key,
                    'customer_name': sale_data.get('customer_name', 'Unknown'),
                    'customer_phone': sale_data.get('customer_phone', ''),
                    'customer_address': sale_data.get('customer_address', ''),
                    'order_note': sale_data.get('order_note', ''),
                    'delivery_option': sale_data.get('delivery_option', 'no_delivery'),
                    'delivery_charge': sale_data.get('delivery_charge', 0),
                    'advance_payment': sale_data.get('advance_payment', 0),
                    'remaining_amount': sale_data.get('remaining_amount', 0),
                    'subtotal': sale_data.get('subtotal', 0),
                    'sale_date': sale_data.get('sale_date'),
                    'order_status': sale_data.get('order_status', 'pending'),
                    'order_items': [],
                    'order_total': 0
                }
            
            # Add item to order
            orders[order_id_key]['order_items'].append({
                'id': sale.id,
                'product_name': sale_data.get('product_name', 'Unknown'),
                'product_id': sale_data.get('product_id', ''),
                'category': sale_data.get('category', ''),
                'size': sale_data.get('size', ''),
                'color': sale_data.get('color', ''),
                'quantity': sale_data.get('quantity', 1),
                'unit_price': sale_data.get('unit_price', 0),
                'total_price': sale_data.get('total_price', 0)
            })
            
            # Update order total
            orders[order_id_key]['order_total'] += sale_data.get('total_price', 0)
        
        # Add delivery charge to order total
        for order_id_key, order_data in orders.items():
            order_data['order_total'] += order_data.get('delivery_charge', 0)
        
        order = orders[order_id]
        
        # Get products, categories, sizes, and colors for the form
        products_ref = db.collection('products')
        products_docs = list(products_ref.stream())
        products = [{'id': doc.id, **doc.to_dict()} for doc in products_docs]
        
        categories_ref = db.collection('categories')
        categories_docs = list(categories_ref.stream())
        categories = [{'id': doc.id, **doc.to_dict()} for doc in categories_docs]
        
        sizes_ref = db.collection('sizes')
        sizes_docs = list(sizes_ref.stream())
        sizes = [{'id': doc.id, **doc.to_dict()} for doc in sizes_docs]
        
        colors_ref = db.collection('colors')
        colors_docs = list(colors_ref.stream())
        colors = [{'id': doc.id, **doc.to_dict()} for doc in colors_docs]
        
        return render_template('edit_order.html', 
                             order=order, 
                             products=products, 
                             categories=categories, 
                             sizes=sizes, 
                             colors=colors)
        
    except Exception as e:
        flash(f'Error loading order: {str(e)}', 'error')
        return redirect(url_for('sales_orders'))

@app.route('/get_order_details/<order_id>')
def get_order_details(order_id):
    """Get order details for receipt preview"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    try:
        # Get order data
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('order_id', '==', order_id))
        sales = list(sales_query.stream())
        
        if not sales:
            return jsonify({'error': 'Order not found'}), 404
        
        # Group sales by order_id (same as sales_orders route)
        orders = {}
        for sale in sales:
            sale_data = sale.to_dict()
            order_id_key = sale_data.get('order_id', f"single_{sale.id}")
            
            if order_id_key not in orders:
                orders[order_id_key] = {
                    'order_id': order_id_key,
                    'customer_name': sale_data.get('customer_name', 'Unknown'),
                    'customer_phone': sale_data.get('customer_phone', ''),
                    'customer_address': sale_data.get('customer_address', ''),
                    'order_note': sale_data.get('order_note', ''),
                    'delivery_option': sale_data.get('delivery_option', 'no_delivery'),
                    'delivery_charge': sale_data.get('delivery_charge', 0),
                    'advance_payment': sale_data.get('advance_payment', 0),
                    'remaining_amount': sale_data.get('remaining_amount', 0),
                    'subtotal': sale_data.get('subtotal', 0),
                    'sale_date': sale_data.get('sale_date'),
                    'order_status': sale_data.get('order_status', 'pending'),
                    'order_items': [],
                    'order_total': 0
                }
            
            # Add item to order
            orders[order_id_key]['order_items'].append({
                'id': sale.id,
                'product_name': sale_data.get('product_name', 'Unknown'),
                'product_id': sale_data.get('product_id', ''),
                'category': sale_data.get('category', ''),
                'size': sale_data.get('size', ''),
                'color': sale_data.get('color', ''),
                'quantity': sale_data.get('quantity', 1),
                'unit_price': sale_data.get('unit_price', 0),
                'total_price': sale_data.get('total_price', 0)
            })
            
            # Update order total
            orders[order_id_key]['order_total'] += sale_data.get('total_price', 0)
        
        # Add delivery charge to order total
        for order_id_key, order_data in orders.items():
            order_data['order_total'] += order_data.get('delivery_charge', 0)
        
        order = orders[order_id]
        
        return jsonify({
            'success': True,
            'order': order
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/update_order', methods=['POST'])
def update_order():
    """Update order details"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        return jsonify({'error': 'Permission denied'}), 403
    
    data = request.get_json()
    order_id = data.get('order_id')
    
    if not order_id:
        return jsonify({'error': 'Order ID is required'}), 400
    
    try:
        # Get current order data
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('order_id', '==', order_id))
        sales = list(sales_query.stream())
        
        if not sales:
            return jsonify({'error': 'Order not found'}), 404
        
        # Update customer information
        customer_name = data.get('customer_name', '').strip()
        customer_phone = data.get('customer_phone', '').strip()
        customer_address = data.get('customer_address', '').strip()
        order_note = data.get('order_note', '').strip()
        delivery_option = data.get('delivery_option', 'no_delivery')
        delivery_charge = float(data.get('delivery_charge', 0))
        advance_payment = float(data.get('advance_payment', 0))
        
        # Handle order items if provided
        order_items = data.get('order_items', [])
        if order_items:
            # Delete existing sales records for this order
            batch = db.batch()
            for sale in sales:
                sale_ref = db.collection('sales').document(sale.id)
                batch.delete(sale_ref)
            
            # Create new sales records for each item
            subtotal = 0
            for item in order_items:
                subtotal += item.get('total_price', 0)
                sale_data = {
                    'order_id': order_id,
                    'customer_name': customer_name,
                    'customer_phone': customer_phone,
                    'customer_address': customer_address,
                    'order_note': order_note,
                    'delivery_option': delivery_option,
                    'delivery_charge': delivery_charge,
                    'advance_payment': advance_payment,
                    'remaining_amount': max(0, subtotal + delivery_charge - advance_payment),
                    'subtotal': subtotal,
                    'product_name': item.get('product_name', ''),
                    'size': item.get('size', ''),
                    'color': item.get('color', ''),
                    'quantity': item.get('quantity', 1),
                    'unit_price': item.get('unit_price', 0),
                    'total_price': item.get('total_price', 0),
                    'sale_date': datetime.now(),
                    'created_by': session['user_id'],
                    'status': 'completed',
                    'order_status': 'pending',
                    'status_updated_at': datetime.now(),
                    'status_updated_by': session['user_id']
                }
                batch.set(db.collection('sales').document(), sale_data)
            
            # Commit all updates
            batch.commit()
        else:
            # Calculate remaining amount from existing items
            subtotal = sum(sale.to_dict().get('total_price', 0) for sale in sales)
            grand_total = subtotal + delivery_charge
            remaining_amount = max(0, grand_total - advance_payment)
            
            # Update each sale record
            batch = db.batch()
            for sale in sales:
                sale_ref = db.collection('sales').document(sale.id)
                batch.update(sale_ref, {
                    'customer_name': customer_name,
                    'customer_phone': customer_phone,
                    'customer_address': customer_address,
                    'order_note': order_note,
                    'delivery_option': delivery_option,
                    'delivery_charge': delivery_charge,
                    'advance_payment': advance_payment,
                    'remaining_amount': remaining_amount,
                    'subtotal': subtotal
                })
            
            # Commit all updates
            batch.commit()
        
        # Log activity
        activity_data = {
            'action': 'Order Updated',
            'details': f"Order {order_id} details updated by {session['username']}",
            'user_id': session['user_id'],
            'username': session['username'],
            'timestamp': datetime.now()
        }
        db.collection('activities').add(activity_data)
        
        return jsonify({
            'success': True,
            'message': 'Order updated successfully',
            'order_id': order_id
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/export_sales_analytics')
def export_sales_analytics():
    """Export sales analytics with charts for daily or monthly reports"""
    try:
        period = request.args.get('period', 'daily')  # daily or monthly
        date_str = request.args.get('date', '')
        
        if not date_str:
            return jsonify({'error': 'Date parameter is required'}), 400
        
        # Parse date based on period type
        if period == 'daily':
            target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            start_date = target_date
            end_date = target_date
        else:  # monthly
            year, month = map(int, date_str.split('-'))
            start_date = datetime(year, month, 1).date()
            # Get last day of month
            if month == 12:
                end_date = datetime(year + 1, 1, 1).date() - timedelta(days=1)
            else:
                end_date = datetime(year, month + 1, 1).date() - timedelta(days=1)
        
        # Get all sales records
        sales_ref = db.collection('sales')
        sales_query = sales_ref.stream()
        
        sold_items = []
        returned_items = []
        
        for doc in sales_query:
            sale_data = doc.to_dict()
            sale_data['id'] = doc.id
            
            # Extract date from various fields
            sale_date = None
            
            # Check sale_date first
            sale_date_field = sale_data.get('sale_date')
            if sale_date_field:
                if hasattr(sale_date_field, 'date'):
                    sale_date = sale_date_field.date()
                elif isinstance(sale_date_field, str):
                    sale_date = datetime.strptime(sale_date_field, '%Y-%m-%d').date()
            
            # Extract from order_id if no sale_date
            if not sale_date:
                order_id = sale_data.get('order_id', '')
                if order_id.startswith('ORDER') and len(order_id) >= 14:
                    try:
                        date_str_from_id = order_id[5:13]  # Extract YYYYMMDD
                        sale_date = datetime.strptime(date_str_from_id, '%Y%m%d').date()
                    except:
                        pass
            
            # Check created_at as fallback
            if not sale_date:
                created_at = sale_data.get('created_at')
                if created_at:
                    if hasattr(created_at, 'date'):
                        sale_date = created_at.date()
                    elif isinstance(created_at, str):
                        sale_date = datetime.fromisoformat(created_at.replace('Z', '+00:00')).date()
            
            # Filter by date range
            if sale_date and start_date <= sale_date <= end_date:
                # Get product, size, and color names
                product_name = get_name_from_id('products', sale_data.get('product_id'))
                size_name = get_name_from_id('sizes', sale_data.get('size'))
                color_name = get_name_from_id('colors', sale_data.get('color'))
                
                item_data = {
                    'Product Name': product_name,
                    'Size': size_name,
                    'Color': color_name,
                    'Quantity': sale_data.get('quantity', 0),
                    'Unit Price': sale_data.get('unit_price', 0),
                    'Total Price': sale_data.get('total_price', 0),
                    'Date Sold': sale_date.strftime('%Y-%m-%d'),
                    'Customer': sale_data.get('customer_name', ''),
                    'Order ID': sale_data.get('order_id', ''),
                    'Created By': sale_data.get('created_by_name', 'Unknown User'),
                    'Status': sale_data.get('order_status', 'pending')
                }
                
                # Categorize by status - check both order status and item status
                order_status = sale_data.get('order_status', 'pending')
                item_status = sale_data.get('item_status', 'sold')
                
                if order_status == 'returned' or item_status == 'returned':
                    returned_items.append(item_data)
                else:
                    sold_items.append(item_data)
        
        # Create Excel file with multiple sheets
        output = BytesIO()
        
        if PANDAS_AVAILABLE:
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                # Sold Items Sheet
                if sold_items:
                    sold_df = pd.DataFrame(sold_items)
                    sold_df.to_excel(writer, sheet_name='Sold Items', index=False)
                    
                    # Create charts for sold items
                    _create_sales_charts(sold_df, writer, 'Top Selling Products', period)
                
                # Returned Items Sheet
                if returned_items:
                    returned_df = pd.DataFrame(returned_items)
                    returned_df.to_excel(writer, sheet_name='Returned Items', index=False)
                    
                    # Create charts for returned items
                    _create_sales_charts(returned_df, writer, 'Top Returned Products', period)
                
                # Summary Sheet
                summary_data = {
                    'Metric': ['Total Sold Items', 'Total Returned Items', 'Total Revenue', 'Total Returns Value'],
                    'Value': [
                        len(sold_items),
                        len(returned_items),
                        sum(item['Total Price'] for item in sold_items),
                        sum(item['Total Price'] for item in returned_items)
                    ]
                }
                summary_df = pd.DataFrame(summary_data)
                summary_df.to_excel(writer, sheet_name='Summary', index=False)
        else:
            # Fallback: Create simple Excel without pandas
            from openpyxl import Workbook
            workbook = Workbook()
            
            # Remove default sheet and create new ones
            workbook.remove(workbook.active)
            
            # Sold Items Sheet
            if sold_items:
                sold_sheet = workbook.create_sheet('Sold Items')
                if sold_items:
                    # Add headers
                    headers = list(sold_items[0].keys())
                    for col, header in enumerate(headers, 1):
                        sold_sheet.cell(row=1, column=col, value=header)
                    
                    # Add data
                    for row, item in enumerate(sold_items, 2):
                        for col, header in enumerate(headers, 1):
                            sold_sheet.cell(row=row, column=col, value=item.get(header, ''))
            
            # Summary Sheet
            summary_sheet = workbook.create_sheet('Summary')
            summary_sheet.cell(row=1, column=1, value='Metric')
            summary_sheet.cell(row=1, column=2, value='Value')
            summary_sheet.cell(row=2, column=1, value='Total Sold Items')
            summary_sheet.cell(row=2, column=2, value=len(sold_items))
            summary_sheet.cell(row=3, column=1, value='Total Returned Items')
            summary_sheet.cell(row=3, column=2, value=len(returned_items))
            summary_sheet.cell(row=4, column=1, value='Total Revenue')
            summary_sheet.cell(row=4, column=2, value=sum(item['Total Price'] for item in sold_items))
            summary_sheet.cell(row=5, column=1, value='Total Returns Value')
            summary_sheet.cell(row=5, column=2, value=sum(item['Total Price'] for item in returned_items))
            
            workbook.save(output)
        
        output.seek(0)
        
        # Generate filename
        if period == 'daily':
            filename = f'sales_report_{date_str}.xlsx'
        else:
            filename = f'sales_report_{date_str}.xlsx'
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        print(f"Error in export_sales_analytics: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/export_delivery_route')
def export_delivery_route():
    """Enhanced delivery report with route optimization and delivery checklist"""
    try:
        selected_date = request.args.get('date')
        
        if not selected_date:
            return jsonify({'error': 'Date is required'}), 400
        
        # Convert date to datetime object
        selected_dt = datetime.strptime(selected_date, '%Y-%m-%d')
        
        # Get all delivered orders that were marked as delivered on the selected date
        sales_ref = db.collection('sales')
        delivered_orders = []
        total_delivered_orders = 0
        matching_orders = 0
        
        for doc in sales_ref.stream():
            sale_data = doc.to_dict()
            
            # Only include delivered orders
            if sale_data.get('order_status') == 'delivered':
                total_delivered_orders += 1
                
                # Get the date when this order was marked as delivered (status_updated_at)
                status_updated_at = sale_data.get('status_updated_at')
                delivered_date = None
                
                # Debug: Print what we're working with
                print(f"🔍 Order {sale_data.get('order_id', '')} - status_updated_at: {status_updated_at} (type: {type(status_updated_at)})")
                
                if status_updated_at:
                    try:
                        if hasattr(status_updated_at, 'timestamp'):
                            # Convert Firestore timestamp to datetime
                            delivered_date = datetime.fromtimestamp(status_updated_at.timestamp()).date()
                        elif isinstance(status_updated_at, str):
                            # Parse ISO format string
                            delivered_date = datetime.fromisoformat(status_updated_at.replace('Z', '+00:00')).date()
                        elif hasattr(status_updated_at, 'date'):
                            # Direct Firestore timestamp
                            delivered_date = status_updated_at.date()
                        else:
                            # Try to convert directly to datetime
                            delivered_date = status_updated_at.date() if hasattr(status_updated_at, 'date') else None
                    except Exception as e:
                        print(f"❌ Error parsing date for order {sale_data.get('order_id', '')}: {e}")
                        delivered_date = None
                else:
                    print(f"⚠️ Order {sale_data.get('order_id', '')} has no status_updated_at field")
                
                # Check if this order was marked as delivered on the selected date
                if delivered_date and delivered_date == selected_dt.date():
                    matching_orders += 1
                    print(f"✅ Found order {sale_data.get('order_id', '')} marked as delivered on {delivered_date}")
                    
                    # Get product details
                    product_name = sale_data.get('product_name', '')
                    size_name = get_name_from_id('sizes', sale_data.get('size'))
                    color_name = get_name_from_id('colors', sale_data.get('color'))
                    
                    # Determine delivery type
                    delivery_option = sale_data.get('delivery_option', 'no_delivery')
                    delivery_type = 'Inside Dhaka' if delivery_option == 'inside_dhaka' else 'Outside Dhaka' if delivery_option == 'outside_dhaka' else 'Pickup'
                    
                    delivered_orders.append({
                        'Order ID': sale_data.get('order_id', ''),
                        'Customer Name': sale_data.get('customer_name', ''),
                        'Phone': sale_data.get('customer_phone', ''),
                        'Address': sale_data.get('customer_address', ''),
                        'Product': product_name,
                        'Size': size_name,
                        'Color': color_name,
                        'Quantity': sale_data.get('quantity', 0),
                        'Delivery Type': delivery_type,
                        'Total Amount': sale_data.get('total_price', 0),
                        'Advance Payment': sale_data.get('advance_payment', 0),
                        'Remaining Amount': sale_data.get('remaining_amount', 0),
                        'Order Note': sale_data.get('order_note', ''),
                        'Delivered Date': delivered_date.strftime('%Y-%m-%d')
                    })
                else:
                    print(f"⏭️ Order {sale_data.get('order_id', '')} was marked as delivered on {delivered_date} (not {selected_dt.date()})")
        
        print(f"📊 Summary: Found {total_delivered_orders} total delivered orders, {matching_orders} marked as delivered on {selected_dt.date()}")
        
        # Sort by delivery type and address for route optimization
        delivered_orders.sort(key=lambda x: (x['Delivery Type'], x['Address']))
        
        # Group orders by customer for better formatting
        grouped_orders = {}
        for order in delivered_orders:
            order_id = order['Order ID']
            if order_id not in grouped_orders:
                grouped_orders[order_id] = {
                    'Order ID': order['Order ID'],
                    'Customer Name': order['Customer Name'],
                    'Phone': order['Phone'],
                    'Address': order['Address'],
                    'Delivery Type': order['Delivery Type'],
                    'Total Amount': order['Total Amount'],
                    'Advance Payment': order['Advance Payment'],
                    'Remaining Amount': order['Remaining Amount'],
                    'Order Note': order['Order Note'],
                    'Delivered Date': order['Delivered Date'],
                    'Products': []
                }
            
            # Add product details to the grouped order
            grouped_orders[order_id]['Products'].append({
                'Product': order['Product'],
                'Size': order['Size'],
                'Color': order['Color'],
                'Quantity': order['Quantity']
            })
        
        # Create formatted delivery list
        formatted_delivery_list = []
        for order_id, order_data in grouped_orders.items():
            # First row: Customer info + first product
            if order_data['Products']:
                first_product = order_data['Products'][0]
                formatted_delivery_list.append({
                    'Order ID': order_data['Order ID'],
                    'Customer Name': order_data['Customer Name'],
                    'Phone': order_data['Phone'],
                    'Address': order_data['Address'],
                    'Product': first_product['Product'],
                    'Size': first_product['Size'],
                    'Color': first_product['Color'],
                    'Quantity': first_product['Quantity'],
                    'Delivery Type': order_data['Delivery Type'],
                    'Total Amount': order_data['Total Amount'],
                    'Advance Payment': order_data['Advance Payment'],
                    'Remaining Amount': order_data['Remaining Amount'],
                    'Order Note': order_data['Order Note'],
                    'Delivered Date': order_data['Delivered Date']
                })
                
                # Additional rows: Empty customer info + remaining products
                for product in order_data['Products'][1:]:
                    formatted_delivery_list.append({
                        'Order ID': '',  # Empty for grouping
                        'Customer Name': '',  # Empty for grouping
                        'Phone': '',  # Empty for grouping
                        'Address': '',  # Empty for grouping
                        'Product': product['Product'],
                        'Size': product['Size'],
                        'Color': product['Color'],
                        'Quantity': product['Quantity'],
                        'Delivery Type': '',  # Empty for grouping
                        'Total Amount': '',  # Empty for grouping
                        'Advance Payment': '',  # Empty for grouping
                        'Remaining Amount': '',  # Empty for grouping
                        'Order Note': '',  # Empty for grouping
                        'Delivered Date': ''  # Empty for grouping
                    })
                
                # Add blank row after each order for better readability
                formatted_delivery_list.append({
                    'Order ID': '',  # Empty row
                    'Customer Name': '',  # Empty row
                    'Phone': '',  # Empty row
                    'Address': '',  # Empty row
                    'Product': '',  # Empty row
                    'Size': '',  # Empty row
                    'Color': '',  # Empty row
                    'Quantity': '',  # Empty row
                    'Delivery Type': '',  # Empty row
                    'Total Amount': '',  # Empty row
                    'Advance Payment': '',  # Empty row
                    'Remaining Amount': '',  # Empty row
                    'Order Note': '',  # Empty row
                        'Delivered Date': ''  # Empty row
                })
        
        # Create Excel file with multiple sheets
        output = BytesIO()
        
        if PANDAS_AVAILABLE:
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                # Sheet 1: Delivery List (formatted)
                df_delivery = pd.DataFrame(formatted_delivery_list)
                df_delivery.to_excel(writer, sheet_name='Delivery List', index=False)
                
                # Sheet 2: Route Optimization (grouped by area)
                inside_dhaka_formatted = [order for order in formatted_delivery_list if order['Delivery Type'] == 'Inside Dhaka']
                outside_dhaka_formatted = [order for order in formatted_delivery_list if order['Delivery Type'] == 'Outside Dhaka']
                
                if inside_dhaka_formatted:
                    df_inside = pd.DataFrame(inside_dhaka_formatted)
                    df_inside.to_excel(writer, sheet_name='Inside Dhaka Route', index=False)
                
                if outside_dhaka_formatted:
                    df_outside = pd.DataFrame(outside_dhaka_formatted)
                    df_outside.to_excel(writer, sheet_name='Outside Dhaka Route', index=False)
                
                # Sheet 3: Delivery Checklist (grouped by order)
                checklist_data = []
                for order_id, order_data in grouped_orders.items():
                    # Combine all products for this order
                    products_list = []
                    total_quantity = 0
                    for product in order_data['Products']:
                        products_list.append(f"{product['Product']} ({product['Size']}, {product['Color']})")
                        total_quantity += product['Quantity']
                    
                    products_text = '; '.join(products_list)
                    
                    checklist_data.append({
                        'Order ID': order_data['Order ID'],
                        'Customer': order_data['Customer Name'],
                        'Phone': order_data['Phone'],
                        'Address': order_data['Address'],
                        'Products': products_text,
                        'Quantity': total_quantity,
                        'Amount to Collect': order_data['Remaining Amount'],
                        'Delivery Confirmed': '',  # Empty for driver to check
                        'Payment Received': '',    # Empty for driver to check
                        'Customer Signature': '',  # Empty for driver to sign
                        'Driver Notes': ''         # Empty for driver notes
                    })
                
                df_checklist = pd.DataFrame(checklist_data)
                df_checklist.to_excel(writer, sheet_name='Delivery Checklist', index=False)
                
                # Style the worksheets
                workbook = writer.book
                
                # Style Delivery List
                ws_delivery = writer.sheets['Delivery List']
                _style_delivery_sheet(ws_delivery)
                
                # Style Route sheets
                if 'Inside Dhaka Route' in writer.sheets:
                    _style_delivery_sheet(writer.sheets['Inside Dhaka Route'])
                if 'Outside Dhaka Route' in writer.sheets:
                    _style_delivery_sheet(writer.sheets['Outside Dhaka Route'])
                
                # Style Checklist
                ws_checklist = writer.sheets['Delivery Checklist']
                _style_checklist_sheet(ws_checklist)
        else:
            # Fallback: Create simple Excel without pandas
            from openpyxl import Workbook
            workbook = Workbook()
            
            # Remove default sheet and create new ones
            workbook.remove(workbook.active)
            
            # Sheet 1: Delivery List
            delivery_sheet = workbook.create_sheet('Delivery List')
            if formatted_delivery_list:
                headers = list(formatted_delivery_list[0].keys())
                for col, header in enumerate(headers, 1):
                    delivery_sheet.cell(row=1, column=col, value=header)
                
                for row, item in enumerate(formatted_delivery_list, 2):
                    for col, header in enumerate(headers, 1):
                        delivery_sheet.cell(row=row, column=col, value=item.get(header, ''))
            
            # Sheet 2: Delivery Checklist
            checklist_sheet = workbook.create_sheet('Delivery Checklist')
            checklist_headers = ['Order ID', 'Customer', 'Phone', 'Address', 'Products', 'Quantity', 'Amount to Collect', 'Delivery Confirmed', 'Payment Received', 'Customer Signature', 'Driver Notes']
            
            for col, header in enumerate(checklist_headers, 1):
                checklist_sheet.cell(row=1, column=col, value=header)
            
            checklist_data = []
            for order_id, order_data in grouped_orders.items():
                # Combine all products for this order
                products_list = []
                total_quantity = 0
                for product in order_data['Products']:
                    products_list.append(f"{product['Product']} ({product['Size']}, {product['Color']})")
                    total_quantity += product['Quantity']
                
                products_text = '; '.join(products_list)
                
                checklist_data.append({
                    'Order ID': order_data['Order ID'],
                    'Customer': order_data['Customer Name'],
                    'Phone': order_data['Phone'],
                    'Address': order_data['Address'],
                    'Products': products_text,
                    'Quantity': total_quantity,
                    'Amount to Collect': order_data['Remaining Amount'],
                    'Delivery Confirmed': '',  # Empty for driver to check
                    'Payment Received': '',    # Empty for driver to check
                    'Customer Signature': '',  # Empty for driver to sign
                    'Driver Notes': ''         # Empty for driver notes
                })
            
            for row, item in enumerate(checklist_data, 2):
                checklist_sheet.cell(row=row, column=1, value=item['Order ID'])
                checklist_sheet.cell(row=row, column=2, value=item['Customer'])
                checklist_sheet.cell(row=row, column=3, value=item['Phone'])
                checklist_sheet.cell(row=row, column=4, value=item['Address'])
                checklist_sheet.cell(row=row, column=5, value=item['Products'])
                checklist_sheet.cell(row=row, column=6, value=item['Quantity'])
                checklist_sheet.cell(row=row, column=7, value=item['Amount to Collect'])
                checklist_sheet.cell(row=row, column=8, value=item['Delivery Confirmed'])
                checklist_sheet.cell(row=row, column=9, value=item['Payment Received'])
                checklist_sheet.cell(row=row, column=10, value=item['Customer Signature'])
                checklist_sheet.cell(row=row, column=11, value=item['Driver Notes'])
            
            workbook.save(output)
        
        # Return Excel file
        output.seek(0)
        from flask import Response
        return Response(
            output.getvalue(),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={'Content-Disposition': f'attachment; filename=delivery_route_{selected_date}.xlsx'}
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

def _create_sales_charts(df, writer, chart_title, period):
    """Create charts for sales data"""
    try:
        if df.empty:
            return
        
        # Group by product name and sum quantities
        product_stats = df.groupby('Product Name').agg({
            'Quantity': 'sum',
            'Total Price': 'sum'
        }).reset_index()
        
        # Sort by quantity and get top 10
        top_products = product_stats.nlargest(10, 'Quantity')
        
        if top_products.empty:
            return
        
        # Create bar chart
        plt.figure(figsize=(12, 8))
        bars = plt.bar(range(len(top_products)), top_products['Quantity'])
        plt.title(f'{chart_title} - {period.title()} Report', fontsize=16, fontweight='bold')
        plt.xlabel('Products', fontsize=12)
        plt.ylabel('Quantity Sold', fontsize=12)
        plt.xticks(range(len(top_products)), top_products['Product Name'], rotation=45, ha='right')
        
        # Add value labels on bars
        for i, bar in enumerate(bars):
            height = bar.get_height()
            plt.text(bar.get_x() + bar.get_width()/2., height + 0.1,
                    f'{int(height)}', ha='center', va='bottom')
        
        plt.tight_layout()
        
        # Save chart to BytesIO
        chart_buffer = BytesIO()
        plt.savefig(chart_buffer, format='png', dpi=300, bbox_inches='tight')
        chart_buffer.seek(0)
        plt.close()
        
        # Create pie chart
        plt.figure(figsize=(10, 8))
        # Get top 5 for pie chart
        top_5 = top_products.head(5)
        others_qty = top_products.iloc[5:]['Quantity'].sum() if len(top_products) > 5 else 0
        
        labels = list(top_5['Product Name'])
        sizes = list(top_5['Quantity'])
        
        if others_qty > 0:
            labels.append('Others')
            sizes.append(others_qty)
        
        colors = plt.cm.Set3(range(len(labels)))
        wedges, texts, autotexts = plt.pie(sizes, labels=labels, autopct='%1.1f%%', 
                                          colors=colors, startangle=90)
        
        plt.title(f'{chart_title} Distribution - {period.title()} Report', 
                 fontsize=16, fontweight='bold')
        
        # Improve text readability
        for autotext in autotexts:
            autotext.set_color('white')
            autotext.set_fontweight('bold')
        
        plt.axis('equal')
        plt.tight_layout()
        
        # Save pie chart to BytesIO
        pie_buffer = BytesIO()
        plt.savefig(pie_buffer, format='png', dpi=300, bbox_inches='tight')
        pie_buffer.seek(0)
        plt.close()
        
        # Add charts to Excel
        workbook = writer.book
        
        # Create charts sheet
        chart_sheet_name = f'{chart_title.replace(" ", "_")}_Charts'
        chart_sheet = workbook.create_sheet(chart_sheet_name)
        
        # Add bar chart
        from openpyxl.drawing.image import Image
        bar_img = Image(chart_buffer)
        bar_img.width = 600
        bar_img.height = 400
        chart_sheet.add_image(bar_img, 'A1')
        
        # Add pie chart
        pie_img = Image(pie_buffer)
        pie_img.width = 500
        pie_img.height = 400
        chart_sheet.add_image(pie_img, 'K1')
        
        # Add summary data
        from openpyxl.styles import Font
        chart_sheet['A25'] = 'Top Products Summary:'
        chart_sheet['A25'].font = Font(bold=True, size=14)
        
        row = 26
        for _, product in top_products.iterrows():
            chart_sheet[f'A{row}'] = product['Product Name']
            chart_sheet[f'B{row}'] = product['Quantity']
            chart_sheet[f'C{row}'] = f"৳{product['Total Price']:.2f}"
            row += 1
        
        # Style the summary
        chart_sheet['A26'].font = Font(bold=True)
        chart_sheet['B26'].font = Font(bold=True)
        chart_sheet['C26'].font = Font(bold=True)
        
        
    except Exception as e:
        print(f"Error creating charts: {str(e)}")
        plt.close('all')  # Close any open plots

def _style_delivery_sheet(worksheet):
    """Style the delivery sheet"""
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    
    # Header styling
    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='366092', end_color='366092', fill_type='solid')
    header_alignment = Alignment(horizontal='center', vertical='center')
    
    # Apply header styling
    for cell in worksheet[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
    
    # Auto-adjust column widths
    for column in worksheet.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        worksheet.column_dimensions[column_letter].width = adjusted_width

def _style_checklist_sheet(worksheet):
    """Style the checklist sheet"""
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    
    # Header styling
    header_font = Font(bold=True, color='FFFFFF')
    header_fill = PatternFill(start_color='28a745', end_color='28a745', fill_type='solid')
    header_alignment = Alignment(horizontal='center', vertical='center')
    
    # Apply header styling
    for cell in worksheet[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = header_alignment
    
    # Auto-adjust column widths
    for column in worksheet.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        worksheet.column_dimensions[column_letter].width = adjusted_width

@app.route('/export_simple_csv')
def export_simple_csv():
    """Export simple CSV report without complex date filtering"""
    try:
        from io import StringIO
        import csv
        
        # Get all sales data
        sales_ref = db.collection('sales')
        sales_data = []
        
        for doc in sales_ref.stream():
            sale_data = doc.to_dict()
            
            # Extract date from order_id
            order_id = sale_data.get('order_id', '')
            sale_date = 'Unknown'
            
            if order_id.startswith('ORDER') and len(order_id) >= 13:
                try:
                    date_str = order_id[5:13]  # Extract "20251009" from "ORDER20251009150400"
                    sale_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
                except ValueError:
                    pass
            
            sales_data.append({
                'Order ID': sale_data.get('order_id', ''),
                'Customer Name': sale_data.get('customer_name', ''),
                'Phone': sale_data.get('customer_phone', ''),
                'Product': sale_data.get('product_name', ''),
                'Quantity': sale_data.get('quantity', 0),
                'Unit Price': sale_data.get('unit_price', 0),
                'Total Price': sale_data.get('total_price', 0),
                'Sale Date': sale_date,
                'Status': sale_data.get('status', 'pending')
            })
        
        # Create CSV
        output = StringIO()
        writer = csv.DictWriter(output, fieldnames=['Order ID', 'Customer Name', 'Phone', 'Product', 'Quantity', 'Unit Price', 'Total Price', 'Sale Date', 'Status'])
        writer.writeheader()
        writer.writerows(sales_data)
        
        # Return CSV response
        from flask import Response
        return Response(
            output.getvalue(),
            mimetype='text/csv',
            headers={'Content-Disposition': 'attachment; filename=sales_report.csv'}
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/reports')
def reports():
    """Reports page with web-based reports and Excel export functionality"""
    # Get today's date
    today = datetime.now().date()
    
    # Get sales data for today
    sales_ref = db.collection('sales')
    today_sales = []
    total_revenue = 0
    total_orders = 0
    product_stats = {}
    
    for doc in sales_ref.stream():
        sale_data = doc.to_dict()
        
        # Extract date from order_id
        order_id = sale_data.get('order_id', '')
        sale_date = None
        
        if order_id.startswith('ORDER') and len(order_id) >= 13:
            try:
                date_str = order_id[5:13]  # Extract "20251009" from "ORDER20251009150400"
                sale_date = datetime.strptime(date_str, '%Y%m%d').date()
            except ValueError:
                pass
        
        # If date matches today, include in report
        if sale_date == today:
            today_sales.append(sale_data)
            total_revenue += sale_data.get('total_price', 0)
            total_orders += 1
            
            # Track product stats
            product_name = sale_data.get('product_name', '')
            if product_name:
                if product_name not in product_stats:
                    product_stats[product_name] = {'quantity': 0, 'revenue': 0}
                product_stats[product_name]['quantity'] += sale_data.get('quantity', 0)
                product_stats[product_name]['revenue'] += sale_data.get('total_price', 0)
    
    # Sort products by quantity sold
    top_products = sorted(product_stats.items(), key=lambda x: x[1]['quantity'], reverse=True)[:5]
    
    # Get current date for date pickers
    current_date = datetime.now().strftime('%Y-%m-%d')
    current_month = datetime.now().strftime('%Y-%m')
    
    return render_template('reports.html', 
                         today_sales=today_sales,
                         total_revenue=total_revenue,
                         total_orders=total_orders,
                         top_products=top_products,
                         today=today,
                         current_date=current_date,
                         current_month=current_month)

@app.route('/api/report_data')
def api_report_data():
    """API endpoint to get report data for a specific date"""
    try:
        date_str = request.args.get('date')
        if not date_str:
            return jsonify({'success': False, 'error': 'Date parameter is required'}), 400
        
        # Parse the date
        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid date format'}), 400
        
        # Get sales data for the selected date
        sales_ref = db.collection('sales')
        selected_date_sales = []
        total_revenue = 0
        total_orders = 0
        product_stats = {}
        
        for doc in sales_ref.stream():
            sale_data = doc.to_dict()
            
            # Extract date from order_id
            order_id = sale_data.get('order_id', '')
            sale_date = None
            
            if order_id.startswith('ORDER') and len(order_id) >= 13:
                try:
                    date_str_from_id = order_id[5:13]  # Extract "20251009" from "ORDER20251009150400"
                    sale_date = datetime.strptime(date_str_from_id, '%Y%m%d').date()
                except ValueError:
                    pass
            
            # If date matches selected date, include in report
            if sale_date == selected_date:
                # Check if item is not returned
                item_status = sale_data.get('item_status', 'sold')
                if item_status != 'returned':
                    selected_date_sales.append(sale_data)
                    total_revenue += sale_data.get('total_price', 0)
                    total_orders += 1
                    
                    # Track product stats
                    product_name = sale_data.get('product_name', '')
                    if product_name:
                        if product_name not in product_stats:
                            product_stats[product_name] = {'quantity': 0, 'revenue': 0}
                        product_stats[product_name]['quantity'] += sale_data.get('quantity', 0)
                        product_stats[product_name]['revenue'] += sale_data.get('total_price', 0)
        
        # Sort products by quantity sold
        top_products = []
        for product_name, stats in sorted(product_stats.items(), key=lambda x: x[1]['quantity'], reverse=True)[:5]:
            top_products.append({
                'name': product_name,
                'quantity': stats['quantity'],
                'revenue': stats['revenue']
            })
        
        return jsonify({
            'success': True,
            'total_orders': total_orders,
            'total_revenue': total_revenue,
            'top_products': top_products,
            'selected_date': date_str
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/sales_orders')
@monitor_performance
def sales_orders():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('view_sales_orders', False):
        flash('You do not have permission to view sales orders', 'error')
        return redirect(url_for('dashboard'))
    
    # Get filters
    date_filter = request.args.get('date', datetime.now().strftime('%Y-%m-%d'))
    search_query = request.args.get('search', '').strip()
    
    # Get sales - if searching, get all sales; otherwise filter by date
    sales_ref = db.collection('sales')
    
    if search_query:
        # When searching, get all sales (no date filter)
        sales_query = sales_ref.order_by('sale_date', direction=firestore.Query.DESCENDING)
        sales = list(sales_query.stream())
    else:
        # When not searching, filter by selected date
        start_date = datetime.strptime(date_filter, '%Y-%m-%d')
        end_date = datetime(start_date.year, start_date.month, start_date.day, 23, 59, 59)
        
        sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_date)).where(filter=FieldFilter('sale_date', '<=', end_date)).order_by('sale_date', direction=firestore.Query.DESCENDING)
    sales = list(sales_query.stream())
    
    # OPTIMIZATION: Pre-fetch all categories, sizes, and colors in batch
    categories_cache = {}
    sizes_cache = {}
    colors_cache = {}
    
    # Collect all unique IDs first
    all_category_ids = set()
    all_size_ids = set()
    all_color_ids = set()
    
    for sale in sales:
        sale_data = sale.to_dict()
        if sale_data.get('category'):
            all_category_ids.add(sale_data.get('category'))
        if sale_data.get('size'):
            all_size_ids.add(sale_data.get('size'))
        if sale_data.get('color'):
            all_color_ids.add(sale_data.get('color'))
    
    # Batch fetch categories
    if all_category_ids:
        categories_ref = db.collection('categories')
        for cat_id in all_category_ids:
            try:
                doc = categories_ref.document(cat_id).get()
                if doc.exists:
                    categories_cache[cat_id] = doc.to_dict().get('name', 'Unknown')
                else:
                    categories_cache[cat_id] = 'Unknown'
            except:
                categories_cache[cat_id] = 'Unknown'
    
    # Batch fetch sizes
    if all_size_ids:
        sizes_ref = db.collection('sizes')
        for size_id in all_size_ids:
            try:
                doc = sizes_ref.document(size_id).get()
                if doc.exists:
                    sizes_cache[size_id] = doc.to_dict().get('name', 'Unknown')
                else:
                    sizes_cache[size_id] = 'Unknown'
            except:
                sizes_cache[size_id] = 'Unknown'
    
    # Batch fetch colors
    if all_color_ids:
        colors_ref = db.collection('colors')
        for color_id in all_color_ids:
            try:
                doc = colors_ref.document(color_id).get()
                if doc.exists:
                    colors_cache[color_id] = doc.to_dict().get('name', 'Unknown')
                else:
                    colors_cache[color_id] = 'Unknown'
            except:
                colors_cache[color_id] = 'Unknown'
    
    # Group sales by order_id
    orders = {}
    total_revenue = 0
    
    for sale in sales:
        sale_data = sale.to_dict()
        order_id = sale_data.get('order_id', f"single_{sale.id}")
        
        if order_id not in orders:
            orders[order_id] = {
                'order_id': order_id,
                'customer_name': sale_data.get('customer_name', 'Unknown'),
                'customer_phone': sale_data.get('customer_phone', ''),
                'customer_address': sale_data.get('customer_address', ''),
                'order_note': sale_data.get('order_note', ''),
                'delivery_option': sale_data.get('delivery_option', 'no_delivery'),
                'delivery_charge': sale_data.get('delivery_charge', 0),
                'advance_payment': sale_data.get('advance_payment', 0),
                'remaining_amount': sale_data.get('remaining_amount', 0),
                'subtotal': sale_data.get('subtotal', 0),
                'sale_date': sale_data.get('sale_date'),
                'created_by': sale_data.get('created_by', ''),
                'created_by_name': sale_data.get('created_by_name', 'Unknown User'),
                'order_status': sale_data.get('order_status', 'pending'),
                'status_updated_at': sale_data.get('status_updated_at'),
                'status_updated_by': sale_data.get('status_updated_by', ''),
                'order_items': [],
                'order_total': 0
            }
        
        # Get names from cache (no Firebase calls)
        category_name = categories_cache.get(sale_data.get('category'), '')
        size_name = sizes_cache.get(sale_data.get('size'), '')
        color_name = colors_cache.get(sale_data.get('color'), '')
        
        # Add item to order with resolved names
        orders[order_id]['order_items'].append({
            'id': sale.id,
            'product_name': sale_data.get('product_name', 'Unknown'),
            'category_id': sale_data.get('category', ''),
            'category_name': category_name,
            'size_id': sale_data.get('size', ''),
            'size_name': size_name,
            'color_id': sale_data.get('color', ''),
            'color_name': color_name,
            'quantity': sale_data.get('quantity', 1),
            'unit_price': sale_data.get('unit_price', 0),
            'total_price': sale_data.get('total_price', 0),
            'item_status': sale_data.get('item_status', 'sold'),
            'item_status_updated_at': sale_data.get('item_status_updated_at'),
            'item_status_updated_by': sale_data.get('item_status_updated_by', '')
        })
        
        # Update order total
        orders[order_id]['order_total'] += sale_data.get('total_price', 0)
    
    # Add delivery charge to order total
    for order_id, order_data in orders.items():
        order_data['order_total'] += order_data.get('delivery_charge', 0)
        total_revenue += order_data['order_total']
    
    # Convert to list and sort by sale_date (most recent first)
    orders_list = list(orders.values())
    orders_list.sort(key=lambda x: x.get('sale_date', datetime.min), reverse=True)
    
    # Apply search filter if search query is provided
    if search_query:
        filtered_orders = []
        search_lower = search_query.lower()
        
        for order in orders_list:
            # Search in order ID
            if search_lower in order['order_id'].lower():
                filtered_orders.append(order)
                continue
            
            # Search in customer name
            if search_lower in order['customer_name'].lower():
                filtered_orders.append(order)
                continue
            
            # Search in customer phone
            if search_lower in order['customer_phone'].lower():
                filtered_orders.append(order)
                continue
            
            # Search in product names
            for item in order['order_items']:
                if search_lower in item['product_name'].lower():
                    filtered_orders.append(order)
                    break
        
        orders_list = filtered_orders
        # Recalculate total revenue for filtered results
        total_revenue = sum(order['order_total'] for order in orders_list)
    
    return render_template('sales_orders.html', orders=orders_list, selected_date=date_filter, search_query=search_query, total_revenue=total_revenue)

@app.route('/import_excel', methods=['GET', 'POST'])
def import_excel():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if not session.get('permissions', {}).get('import_data', False):
        flash('You do not have permission to import data', 'error')
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        if 'file' not in request.files:
            flash('No file selected', 'error')
            return redirect(request.url)
        
        file = request.files['file']
        if file.filename == '':
            flash('No file selected', 'error')
            return redirect(request.url)
        
        if file and file.filename.endswith('.xlsx'):
            try:
                # Read Excel file using openpyxl
                from openpyxl import load_workbook
                workbook = load_workbook(file)
                worksheet = workbook.active
                
                # Get headers from first row
                headers = [cell.value for cell in worksheet[1]]
                
                # Process each data row
                imported_count = 0
                for row in worksheet.iter_rows(min_row=2, values_only=True):
                    if not any(row):  # Skip empty rows
                        continue
                    
                    # Create dictionary from row data
                    row_data = dict(zip(headers, row))
                    
                    product_id = f"THEO{datetime.now().strftime('%Y%m%d%H%M%S')}{imported_count}"
                    
                    product_data = {
                        'product_id': product_id,
                        'name': str(row_data.get('name', '')),
                        'category': str(row_data.get('category', '')),
                        'size': str(row_data.get('size', '')),
                        'color': str(row_data.get('color', '')),
                        'cost_price': float(row_data.get('cost_price', 0)),
                        'selling_price': float(row_data.get('selling_price', 0)),
                        'quantity': int(row_data.get('quantity', 0)),
                        'total_value': float(row_data.get('cost_price', 0)) * int(row_data.get('quantity', 0)),
                        'description': str(row_data.get('description', '')),
                        'image_url': '',
                        'created_at': datetime.now(),
                        'created_by': session['user_id']
                    }
                    
                    db.collection('products').add(product_data)
                    imported_count += 1
                
                flash(f'Successfully imported {imported_count} products', 'success')
                
            except Exception as e:
                flash(f'Error importing file: {str(e)}', 'error')
        else:
            flash('Please select a valid Excel file', 'error')
    
    return render_template('import_excel.html')

if __name__ == '__main__':
    # Create default admin user if not exists
    users_ref = db.collection('users')
    admin_query = users_ref.where('role', '==', 'admin')
    if not admin_query.get():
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
                'view_sales_orders': True,
                'create_sales': True
            },
            'created_at': datetime.now()
        }
        db.collection('users').add(admin_data)

# Analytics API Routes
@app.route('/api/daily_sales/<date>')
def api_daily_sales(date):
    """Get total sales for a specific date"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        # Parse date
        from datetime import datetime, timedelta, timedelta
        target_date = datetime.strptime(date, '%Y-%m-%d').date()
        
        # Convert to datetime for Firebase query
        start_datetime = datetime.combine(target_date, datetime.min.time())
        end_datetime = start_datetime + timedelta(days=1)
        
        # Query sales for the specific date
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_datetime)).where(filter=FieldFilter('sale_date', '<', end_datetime))
        sales = list(sales_query.stream())
        
        # Filter out returned and deleted orders for revenue calculation
        valid_sales = [sale for sale in sales if sale.to_dict().get('order_status', 'pending') not in ['returned', 'deleted']]
        
        # Further filter out individual returned items
        total_sales = 0
        for sale in valid_sales:
            sale_data = sale.to_dict()
            item_status = sale_data.get('item_status', 'sold')
            if item_status != 'returned':
                total_sales += sale_data.get('total_price', 0)
        
        return jsonify({
            'date': date,
            'total_sales': total_sales,
            'sales_count': len(sales)
        })
    except Exception as e:
        print(f"Error in daily_sales API: {str(e)}")  # Debug log
        return jsonify({'error': str(e)}), 500

@app.route('/api/monthly_sales/<year>/<month>')
def api_monthly_sales(year, month):
    """Get total sales for a specific month"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        from datetime import datetime, timedelta
        year, month = int(year), int(month)
        
        # Calculate month boundaries as datetime objects
        start_datetime = datetime(year, month, 1)
        if month == 12:
            end_datetime = datetime(year + 1, 1, 1)
        else:
            end_datetime = datetime(year, month + 1, 1)
        
        # Query sales for the month
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_datetime)).where(filter=FieldFilter('sale_date', '<', end_datetime))
        sales = list(sales_query.stream())
        
        # Filter out returned and deleted orders for revenue calculation
        valid_sales = [sale for sale in sales if sale.to_dict().get('order_status', 'pending') not in ['returned', 'deleted']]
        
        # Further filter out individual returned items
        total_sales = 0
        for sale in valid_sales:
            sale_data = sale.to_dict()
            item_status = sale_data.get('item_status', 'sold')
            if item_status != 'returned':
                total_sales += sale_data.get('total_price', 0)
        
        return jsonify({
            'year': year,
            'month': month,
            'total_sales': total_sales,
            'sales_count': len(sales)
        })
    except Exception as e:
        print(f"Error in monthly_sales API: {str(e)}")  # Debug log
        return jsonify({'error': str(e)}), 500

@app.route('/api/sales_analytics')
def api_sales_analytics():
    """Get sales analytics data for charts"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        from datetime import datetime, timedelta, timedelta
        from collections import defaultdict
        
        # Get sales from last 12 months using datetime objects
        end_datetime = datetime.now()
        start_datetime = end_datetime - timedelta(days=365)
        
        sales_ref = db.collection('sales')
        sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_datetime)).where(filter=FieldFilter('sale_date', '<=', end_datetime))
        sales = list(sales_query.stream())
        
        # Group by month
        monthly_data = defaultdict(float)
        for sale in sales:
            sale_data = sale.to_dict()
            sale_date = sale_data.get('sale_date')
            if sale_date:
                # Handle both datetime and string formats
                if isinstance(sale_date, str):
                    sale_date = datetime.strptime(sale_date, '%Y-%m-%d')
                elif hasattr(sale_date, 'date'):
                    sale_date = sale_date.date()
                    sale_date = datetime.combine(sale_date, datetime.min.time())
                
                month_key = f"{sale_date.year}-{sale_date.month:02d}"
                monthly_data[month_key] += sale_data.get('total_price', 0)
        
        # Generate all months in the range (including months with no sales)
        current_date = start_datetime.replace(day=1)
        end_date = end_datetime.replace(day=1)
        
        all_months = []
        while current_date <= end_date:
            month_key = f"{current_date.year}-{current_date.month:02d}"
            all_months.append(month_key)
            # Move to next month
            if current_date.month == 12:
                current_date = current_date.replace(year=current_date.year + 1, month=1)
            else:
                current_date = current_date.replace(month=current_date.month + 1)
        
        # Convert to list format for chart
        months = []
        amounts = []
        for month_key in all_months:
            year, month = month_key.split('-')
            months.append(f"{datetime(int(year), int(month), 1).strftime('%b %Y')}")
            amounts.append(monthly_data.get(month_key, 0))
        
        return jsonify({
            'months': months,
            'amounts': amounts,
            'total_months': len(months)
        })
    except Exception as e:
        print(f"Error in sales_analytics API: {str(e)}")  # Debug log
        return jsonify({'error': str(e)}), 500

@app.route('/api/compare_months')
def api_compare_months():
    """Compare sales between two months"""
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401
    
    try:
        month1 = request.args.get('month1')  # Format: YYYY-MM
        month2 = request.args.get('month2')  # Format: YYYY-MM
        
        if not month1 or not month2:
            return jsonify({'error': 'Both months are required'}), 400
        
        # Parse months
        year1, month1 = map(int, month1.split('-'))
        year2, month2 = map(int, month2.split('-'))
        
        # Get sales for both months
        def get_month_sales(year, month):
            start_datetime = datetime(year, month, 1)
            if month == 12:
                end_datetime = datetime(year + 1, 1, 1)
            else:
                end_datetime = datetime(year, month + 1, 1)
            
            sales_ref = db.collection('sales')
            sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_datetime)).where(filter=FieldFilter('sale_date', '<', end_datetime))
            sales = list(sales_query.stream())
            
            return sum(sale.to_dict().get('total_price', 0) for sale in sales)
        
        sales1 = get_month_sales(year1, month1)
        sales2 = get_month_sales(year2, month2)
        
        # Calculate percentage change
        if sales1 > 0:
            change_percent = ((sales2 - sales1) / sales1) * 100
        else:
            change_percent = 100 if sales2 > 0 else 0
        
        return jsonify({
            'month1': {
                'year': year1,
                'month': month1,
                'sales': sales1,
                'label': f"{datetime(year1, month1, 1).strftime('%B %Y')}"
            },
            'month2': {
                'year': year2,
                'month': month2,
                'sales': sales2,
                'label': f"{datetime(year2, month2, 1).strftime('%B %Y')}"
            },
            'change_percent': round(change_percent, 2),
            'change_amount': sales2 - sales1
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Helper function to get name from ID
def get_name_from_id(collection_name, doc_id):
    """Get the name field from a document by ID"""
    if not doc_id:
        return ''
    
    try:
        doc_ref = db.collection(collection_name).document(doc_id)
        doc = doc_ref.get()
        if doc.exists:
            return doc.to_dict().get('name', '')
        return ''
    except Exception:
        return ''

# Excel Export Routes
@app.route('/export_production_excel')
def export_production_excel():
    try:
        selected_date = request.args.get('date')
        
        if not selected_date:
            return jsonify({'error': 'Date is required'}), 400
        
        # Convert date to datetime object
        selected_dt = datetime.strptime(selected_date, '%Y-%m-%d')
        # Create start and end of day
        start_dt = selected_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = selected_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        # Query sales records (sold items) within date range
        sales_ref = db.collection('sales')
        sold_items = []
        
        # Get all sales records and filter by date in Python
        # This is because created_at field might be None or missing
        sales_query = sales_ref.stream()
        
        for doc in sales_query:
            sale_data = doc.to_dict()
            sale_data['id'] = doc.id
            
            # Try to get date from various fields
            sale_date = None
            
            # Check sale_date first (most reliable for new records)
            sale_date_field = sale_data.get('sale_date')
            if sale_date_field:
                if hasattr(sale_date_field, 'timestamp'):
                    sale_date = datetime.fromtimestamp(sale_date_field.timestamp())
                elif isinstance(sale_date_field, str):
                    sale_date = datetime.fromisoformat(sale_date_field.replace('Z', '+00:00'))
            
            # If no sale_date, try to extract from order_id
            if not sale_date:
                order_id = sale_data.get('order_id', '')
                if order_id.startswith('ORDER'):
                    try:
                        # Extract date from order_id format: ORDER20251009150400
                        date_str = order_id[5:13]  # Extract YYYYMMDD
                        sale_date = datetime.strptime(date_str, '%Y%m%d')
                    except (ValueError, IndexError):
                        pass
            
            # If still no date, try created_at
            if not sale_date:
                created_at = sale_data.get('created_at')
                if created_at:
                    if hasattr(created_at, 'timestamp'):
                        sale_date = datetime.fromtimestamp(created_at.timestamp())
                    elif isinstance(created_at, str):
                        sale_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            
            # If still no date, try timestamp field
            if not sale_date:
                timestamp = sale_data.get('timestamp')
                if timestamp:
                    if hasattr(timestamp, 'timestamp'):
                        sale_date = datetime.fromtimestamp(timestamp.timestamp())
                    elif isinstance(timestamp, str):
                        sale_date = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            
            # If we have a date, check if it matches the selected date
            if sale_date:
                sale_date_obj = sale_date.date()
                selected_date_obj = selected_dt.date()
                
                if sale_date_obj == selected_date_obj:
                    # Check if item is not returned
                    item_status = sale_data.get('item_status', 'sold')
                    order_status = sale_data.get('order_status', 'pending')
                    
                    # Only include items that are not returned
                    if item_status != 'returned' and order_status != 'returned':
                        # Get product details
                        product_name = sale_data.get('product_name', '')
                        size_name = get_name_from_id('sizes', sale_data.get('size'))
                        color_name = get_name_from_id('colors', sale_data.get('color'))
                        
                        sold_items.append({
                            'Product Name': product_name,
                            'Size': size_name,
                            'Color': color_name,
                            'Quantity Sold': sale_data.get('quantity', 0),
                            'Date Sold': sale_date.strftime('%Y-%m-%d')
                        })
        
        
        # Create Excel file in memory
        output = BytesIO()
        
        if PANDAS_AVAILABLE and sold_items:
            # Create DataFrame
            df = pd.DataFrame(sold_items)
            
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name='Production Report', index=False)
                
                # Get the workbook and worksheet
                workbook = writer.book
                worksheet = writer.sheets['Production Report']
                
                # Style the header
                from openpyxl.styles import Font, PatternFill, Alignment
                header_font = Font(bold=True, color="FFFFFF")
                header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
                
                for cell in worksheet[1]:
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = Alignment(horizontal="center")
                
                # Auto-adjust column widths
                for column in worksheet.columns:
                    max_length = 0
                    column_letter = column[0].column_letter
                    for cell in column:
                        try:
                            if len(str(cell.value)) > max_length:
                                max_length = len(str(cell.value))
                        except:
                            pass
                    adjusted_width = min(max_length + 2, 50)
                    worksheet.column_dimensions[column_letter].width = adjusted_width
        else:
            # Fallback: Create simple Excel without pandas
            from openpyxl import Workbook
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = 'Production Report'
            
            if sold_items:
                # Add headers
                headers = list(sold_items[0].keys())
                for col, header in enumerate(headers, 1):
                    worksheet.cell(row=1, column=col, value=header)
                
                # Add data
                for row, item in enumerate(sold_items, 2):
                    for col, header in enumerate(headers, 1):
                        worksheet.cell(row=row, column=col, value=item.get(header, ''))
            
            workbook.save(output)
        
        output.seek(0)
        
        # Generate filename
        filename = f"Production_Report_{selected_date}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/export_delivery_excel')
def export_delivery_excel():
    try:
        selected_date = request.args.get('date')
        
        if not selected_date:
            return jsonify({'error': 'Date is required'}), 400
        
        # Convert date to datetime object
        selected_dt = datetime.strptime(selected_date, '%Y-%m-%d')
        # Create start and end of day
        start_dt = selected_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = selected_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        # Query delivered orders within date range
        sales_ref = db.collection('sales')
        delivered_orders = []
        
        # Get all sales records and filter by status and date in Python
        sales_query = sales_ref.stream()
        
        for doc in sales_query:
            sale_data = doc.to_dict()
            sale_data['id'] = doc.id
            
            # Only include delivered orders
            if sale_data.get('order_status') == 'delivered':
                # Try to get delivery date from various fields
                delivery_date = None
                
                # Check status_updated_at first
                status_updated_at = sale_data.get('status_updated_at')
                if status_updated_at:
                    if hasattr(status_updated_at, 'timestamp'):
                        delivery_date = datetime.fromtimestamp(status_updated_at.timestamp())
                    elif isinstance(status_updated_at, str):
                        delivery_date = datetime.fromisoformat(status_updated_at.replace('Z', '+00:00'))
                
                # If no status_updated_at, try created_at
                if not delivery_date:
                    created_at = sale_data.get('created_at')
                    if created_at:
                        if hasattr(created_at, 'timestamp'):
                            delivery_date = datetime.fromtimestamp(created_at.timestamp())
                        elif isinstance(created_at, str):
                            delivery_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                
                # If we have a delivery date, check if it matches the selected date
                if delivery_date:
                    delivery_date_obj = delivery_date.date()
                    selected_date_obj = selected_dt.date()
                    
                    if delivery_date_obj == selected_date_obj:
                        # Get product details
                        product_name = sale_data.get('product_name', '')
                        size_name = get_name_from_id('sizes', sale_data.get('size'))
                        color_name = get_name_from_id('colors', sale_data.get('color'))
                        
                        # Format order date
                        order_date = sale_data.get('created_at')
                        if order_date:
                            if hasattr(order_date, 'timestamp'):
                                order_date = datetime.fromtimestamp(order_date.timestamp())
                            elif isinstance(order_date, str):
                                order_date = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
                        
                        delivered_orders.append({
                            'Customer Name': sale_data.get('customer_name', ''),
                            'Phone': sale_data.get('customer_phone', ''),
                            'Address': sale_data.get('customer_address', ''),
                            'Delivery Type': 'Inside Dhaka' if sale_data.get('delivery_option') == 'inside_dhaka' else 'Outside Dhaka' if sale_data.get('delivery_option') == 'outside_dhaka' else 'Pickup',
                            'Product': product_name,
                            'Quantity': sale_data.get('quantity', 0),
                            'Order Date': order_date.strftime('%Y-%m-%d') if order_date else '',
                            'Delivered Date': delivery_date.strftime('%Y-%m-%d'),
                            'Total Amount': sale_data.get('total_price', 0)
                        })
        
        # Create Excel file in memory
        output = BytesIO()
        
        if PANDAS_AVAILABLE and delivered_orders:
            # Create DataFrame
            df = pd.DataFrame(delivered_orders)
            
            with pd.ExcelWriter(output, engine='openpyxl') as writer:
                df.to_excel(writer, sheet_name='Delivery Report', index=False)
                
                # Get the workbook and worksheet
                workbook = writer.book
                worksheet = writer.sheets['Delivery Report']
                
                # Style the header
                from openpyxl.styles import Font, PatternFill, Alignment
                header_font = Font(bold=True, color="FFFFFF")
                header_fill = PatternFill(start_color="28a745", end_color="28a745", fill_type="solid")
                
                for cell in worksheet[1]:
                    cell.font = header_font
                    cell.fill = header_fill
                    cell.alignment = Alignment(horizontal="center")
                
                # Auto-adjust column widths
                for column in worksheet.columns:
                    max_length = 0
                    column_letter = column[0].column_letter
                    for cell in column:
                        try:
                            if len(str(cell.value)) > max_length:
                                max_length = len(str(cell.value))
                        except:
                            pass
                    adjusted_width = min(max_length + 2, 50)
                    worksheet.column_dimensions[column_letter].width = adjusted_width
        else:
            # Fallback: Create simple Excel without pandas
            from openpyxl import Workbook
            workbook = Workbook()
            worksheet = workbook.active
            worksheet.title = 'Delivery Report'
            
            if delivered_orders:
                # Add headers
                headers = list(delivered_orders[0].keys())
                for col, header in enumerate(headers, 1):
                    worksheet.cell(row=1, column=col, value=header)
                
                # Add data
                for row, item in enumerate(delivered_orders, 2):
                    for col, header in enumerate(headers, 1):
                        worksheet.cell(row=row, column=col, value=item.get(header, ''))
            
            workbook.save(output)
        
        output.seek(0)
        
        # Generate filename
        filename = f"Delivery_Report_{selected_date}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/export_sales_excel')
def export_sales_excel():
    try:
        selected_date = request.args.get('date')
        
        if not selected_date:
            return jsonify({'error': 'Date is required'}), 400
        
        # Convert date to datetime object
        selected_dt = datetime.strptime(selected_date, '%Y-%m-%d')
        # Create start and end of day
        start_dt = selected_dt.replace(hour=0, minute=0, second=0, microsecond=0)
        end_dt = selected_dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        # Query all sales within date range
        sales_ref = db.collection('sales')
        sales_data = []
        returned_data = []
        product_sales = {}  # For chart data - sold items
        product_returns = {}  # For chart data - returned items
        
        # OPTIMIZATION: Use proper date filtering instead of loading all records
        try:
            # Try to use proper date filtering first
            sales_query = sales_ref.where(filter=FieldFilter('sale_date', '>=', start_dt)).where(filter=FieldFilter('sale_date', '<=', end_dt))
            sales_docs = list(sales_query.stream())
        except:
            # Fallback: if sale_date field doesn't exist, use order_id parsing
            sales_docs = []
            sales_query = sales_ref.stream()
            
            for doc in sales_query:
                sale_data = doc.to_dict()
                sale_data['id'] = doc.id
                
                # Try to get date from order_id
                sale_date = None
                order_id = sale_data.get('order_id', '')
                
                if order_id.startswith('ORDER') and len(order_id) >= 13:
                    try:
                        date_str_from_id = order_id[5:13]  # Extract "20251009" from "ORDER20251009150400"
                        sale_date = datetime.strptime(date_str_from_id, '%Y%m%d')
                    except ValueError:
                        pass
                
                if sale_date and start_dt <= sale_date <= end_dt:
                    sales_docs.append(doc)
        
        # Process the filtered sales
        for doc in sales_docs:
            sale_data = doc.to_dict()
            sale_data['id'] = doc.id
            
            # Try to get date from various fields
            sale_date = None
            
            # Check sale_date field first
            created_at = sale_data.get('created_at')
            if created_at:
                if hasattr(created_at, 'timestamp'):
                    sale_date = datetime.fromtimestamp(created_at.timestamp())
                elif isinstance(created_at, str):
                    sale_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
            
            # If no created_at, try timestamp field
            if not sale_date:
                timestamp = sale_data.get('timestamp')
                if timestamp:
                    if hasattr(timestamp, 'timestamp'):
                        sale_date = datetime.fromtimestamp(timestamp.timestamp())
                    elif isinstance(timestamp, str):
                        sale_date = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            
            # If still no date, try order_date
            if not sale_date:
                order_date = sale_data.get('order_date')
                if order_date:
                    if hasattr(order_date, 'timestamp'):
                        sale_date = datetime.fromtimestamp(order_date.timestamp())
                    elif isinstance(order_date, str):
                        sale_date = datetime.fromisoformat(order_date.replace('Z', '+00:00'))
            
            # Since we already filtered by date, we can skip the date check
            if True:  # All records in sales_docs are already filtered by date
                    # Get product details
                    product_name = sale_data.get('product_name', '')
                    size_name = get_name_from_id('sizes', sale_data.get('size'))
                    color_name = get_name_from_id('colors', sale_data.get('color'))
                    
                    # Determine delivery type
                    delivery_option = sale_data.get('delivery_option', 'no_delivery')
                    delivery_type = 'Inside Dhaka' if delivery_option == 'inside_dhaka' else 'Outside Dhaka' if delivery_option == 'outside_dhaka' else 'Pickup'
                    
                    # Check if this is a returned item first
                    order_status = sale_data.get('order_status', '')
                    item_status = sale_data.get('item_status', '')
                    is_returned = order_status == 'returned' or item_status == 'returned'
                    
                    # Create the base item data
                    item_data = {
                        'Order ID': sale_data.get('order_id', ''),
                        'Customer Name': sale_data.get('customer_name', ''),
                        'Phone': sale_data.get('customer_phone', ''),
                        'Address': sale_data.get('customer_address', ''),
                        'Product': product_name,
                        'Size': size_name,
                        'Color': color_name,
                        'Quantity': sale_data.get('quantity', 0),
                        'Unit Price': sale_data.get('unit_price', 0),
                        'Total Price': sale_data.get('total_price', 0),
                        'Order Date': sale_date.strftime('%Y-%m-%d'),
                        'Created By': sale_data.get('created_by_name', 'Unknown User'),
                        'Status': sale_data.get('status', 'pending'),
                        'Delivery Type': delivery_type,
                        'Advance Payment': sale_data.get('advance_payment', 0),
                        'Remaining Amount': sale_data.get('remaining_amount', 0)
                    }
                    
                    if is_returned:
                        # Add return-specific fields
                        item_data.update({
                            'Return Date': sale_data.get('return_date', sale_data.get('updated_at', '')).strftime('%Y-%m-%d') if sale_data.get('return_date') or sale_data.get('updated_at') else '',
                            'Return Reason': sale_data.get('return_reason', sale_data.get('notes', 'No reason provided')),
                            'Refund Amount': sale_data.get('refund_amount', sale_data.get('total_price', 0))
                        })
                        returned_data.append(item_data)
                        # Track product returns for charts
                        if product_name:
                            if product_name not in product_returns:
                                product_returns[product_name] = 0
                            product_returns[product_name] += sale_data.get('quantity', 0)
                    else:
                        sales_data.append(item_data)
                        # Track product sales for charts
                        if product_name:
                            if product_name not in product_sales:
                                product_sales[product_name] = 0
                            product_sales[product_name] += sale_data.get('quantity', 0)
        
        # OPTIMIZATION: Create Excel file in memory with optimized settings
        output = BytesIO()
        
        # Create Excel without pandas (works on Render)
        from openpyxl import Workbook
        workbook = Workbook()
        
        # Remove default sheet and create new ones
        workbook.remove(workbook.active)
        
        # Sheet 1: Sold Items
        if sales_data:
            sold_sheet = workbook.create_sheet('Sold Items')
            headers = ['Order ID', 'Customer Name', 'Phone', 'Address', 'Product', 'Size', 'Color',
                      'Quantity', 'Unit Price', 'Total Price', 'Order Date', 'Status', 
                      'Delivery Type', 'Advance Payment', 'Remaining Amount']
            
            for col, header in enumerate(headers, 1):
                sold_sheet.cell(row=1, column=col, value=header)
            
            for row, sale in enumerate(sales_data, 2):
                sold_sheet.cell(row=row, column=1, value=sale.get('Order ID', ''))
                sold_sheet.cell(row=row, column=2, value=sale.get('Customer Name', ''))
                sold_sheet.cell(row=row, column=3, value=sale.get('Phone', ''))
                sold_sheet.cell(row=row, column=4, value=sale.get('Address', ''))
                sold_sheet.cell(row=row, column=5, value=sale.get('Product', ''))
                sold_sheet.cell(row=row, column=6, value=sale.get('Size', ''))
                sold_sheet.cell(row=row, column=7, value=sale.get('Color', ''))
                sold_sheet.cell(row=row, column=8, value=sale.get('Quantity', ''))
                sold_sheet.cell(row=row, column=9, value=sale.get('Unit Price', ''))
                sold_sheet.cell(row=row, column=10, value=sale.get('Total Price', ''))
                sold_sheet.cell(row=row, column=11, value=sale.get('Order Date', ''))
                sold_sheet.cell(row=row, column=12, value=sale.get('Status', ''))
                sold_sheet.cell(row=row, column=13, value=sale.get('Delivery Type', ''))
                sold_sheet.cell(row=row, column=14, value=sale.get('Advance Payment', ''))
                sold_sheet.cell(row=row, column=15, value=sale.get('Remaining Amount', ''))
        
        # Sheet 2: Returned Items (Enhanced with return details)
        if returned_data:
            returned_sheet = workbook.create_sheet('Returned Items')
            # Enhanced headers for returned items
            returned_headers = ['Order ID', 'Customer Name', 'Phone', 'Address', 'Product', 'Size', 'Color',
                               'Quantity', 'Unit Price', 'Total Price', 'Original Order Date', 'Return Date', 
                               'Return Status', 'Return Reason', 'Delivery Type', 'Advance Payment', 'Refund Amount']
            
            for col, header in enumerate(returned_headers, 1):
                returned_sheet.cell(row=1, column=col, value=header)
            
            for row, sale in enumerate(returned_data, 2):
                returned_sheet.cell(row=row, column=1, value=sale.get('Order ID', ''))
                returned_sheet.cell(row=row, column=2, value=sale.get('Customer Name', ''))
                returned_sheet.cell(row=row, column=3, value=sale.get('Phone', ''))
                returned_sheet.cell(row=row, column=4, value=sale.get('Address', ''))
                returned_sheet.cell(row=row, column=5, value=sale.get('Product', ''))
                returned_sheet.cell(row=row, column=6, value=sale.get('Size', ''))
                returned_sheet.cell(row=row, column=7, value=sale.get('Color', ''))
                returned_sheet.cell(row=row, column=8, value=sale.get('Quantity', ''))
                returned_sheet.cell(row=row, column=9, value=sale.get('Unit Price', ''))
                returned_sheet.cell(row=row, column=10, value=sale.get('Total Price', ''))
                returned_sheet.cell(row=row, column=11, value=sale.get('Order Date', ''))  # Original order date
                returned_sheet.cell(row=row, column=12, value=sale.get('Return Date', ''))  # When it was returned
                returned_sheet.cell(row=row, column=13, value=sale.get('Status', ''))  # Return status
                returned_sheet.cell(row=row, column=14, value=sale.get('Return Reason', ''))  # Why it was returned
                returned_sheet.cell(row=row, column=15, value=sale.get('Delivery Type', ''))
                returned_sheet.cell(row=row, column=16, value=sale.get('Advance Payment', ''))
                returned_sheet.cell(row=row, column=17, value=sale.get('Refund Amount', ''))  # Amount refunded
        
        # Sheet 3: Summary
        summary_sheet = workbook.create_sheet('Summary')
        summary_sheet.cell(row=1, column=1, value='Metric')
        summary_sheet.cell(row=1, column=2, value='Value')
        summary_sheet.cell(row=2, column=1, value='Total Sold Items')
        summary_sheet.cell(row=2, column=2, value=len(sales_data))
        summary_sheet.cell(row=3, column=1, value='Total Returned Items')
        summary_sheet.cell(row=3, column=2, value=len(returned_data))
        summary_sheet.cell(row=4, column=1, value='Total Revenue')
        summary_sheet.cell(row=4, column=2, value=sum(item.get('Total Price', 0) for item in sales_data))
        summary_sheet.cell(row=5, column=1, value='Total Returns Value')
        summary_sheet.cell(row=5, column=2, value=sum(item.get('Total Price', 0) for item in returned_data))
        
        # Sheet 4: Top Selling Products (Simple table without charts)
        if product_sales:
            top_selling_sheet = workbook.create_sheet('Top Selling Products')
            top_selling_sheet.cell(row=1, column=1, value='Product Name')
            top_selling_sheet.cell(row=1, column=2, value='Quantity Sold')
            
            sorted_products = sorted(product_sales.items(), key=lambda x: x[1], reverse=True)
            for row, (product, quantity) in enumerate(sorted_products[:10], 2):  # Top 10
                top_selling_sheet.cell(row=row, column=1, value=product)
                top_selling_sheet.cell(row=row, column=2, value=quantity)
        
        # Sheet 5: Top Returned Products (Simple table without charts)
        if product_returns:
            top_returned_sheet = workbook.create_sheet('Top Returned Products')
            top_returned_sheet.cell(row=1, column=1, value='Product Name')
            top_returned_sheet.cell(row=1, column=2, value='Quantity Returned')
            
            sorted_returns = sorted(product_returns.items(), key=lambda x: x[1], reverse=True)
            for row, (product, quantity) in enumerate(sorted_returns[:10], 2):  # Top 10
                top_returned_sheet.cell(row=row, column=1, value=product)
                top_returned_sheet.cell(row=row, column=2, value=quantity)
        
        # Sheet 6: Customer Return Analysis
        if returned_data:
            customer_returns_sheet = workbook.create_sheet('Customer Return Analysis')
            customer_returns_sheet.cell(row=1, column=1, value='Customer Name')
            customer_returns_sheet.cell(row=1, column=2, value='Phone')
            customer_returns_sheet.cell(row=1, column=3, value='Total Returns')
            customer_returns_sheet.cell(row=1, column=4, value='Total Return Value')
            customer_returns_sheet.cell(row=1, column=5, value='Most Returned Product')
            customer_returns_sheet.cell(row=1, column=6, value='Return Reasons')
            
            # Group returns by customer
            customer_return_stats = {}
            for return_item in returned_data:
                customer_name = return_item.get('Customer Name', 'Unknown')
                customer_phone = return_item.get('Phone', '')
                product = return_item.get('Product', '')
                return_reason = return_item.get('Return Reason', 'No reason')
                return_value = return_item.get('Total Price', 0)
                
                if customer_name not in customer_return_stats:
                    customer_return_stats[customer_name] = {
                        'phone': customer_phone,
                        'total_returns': 0,
                        'total_value': 0,
                        'products': {},
                        'reasons': set()
                    }
                
                customer_return_stats[customer_name]['total_returns'] += 1
                customer_return_stats[customer_name]['total_value'] += return_value
                customer_return_stats[customer_name]['products'][product] = customer_return_stats[customer_name]['products'].get(product, 0) + 1
                customer_return_stats[customer_name]['reasons'].add(return_reason)
            
            # Write customer analysis data
            row = 2
            for customer_name, stats in customer_return_stats.items():
                most_returned_product = max(stats['products'].items(), key=lambda x: x[1])[0] if stats['products'] else 'N/A'
                reasons_str = ', '.join(list(stats['reasons'])[:3])  # Top 3 reasons
                
                customer_returns_sheet.cell(row=row, column=1, value=customer_name)
                customer_returns_sheet.cell(row=row, column=2, value=stats['phone'])
                customer_returns_sheet.cell(row=row, column=3, value=stats['total_returns'])
                customer_returns_sheet.cell(row=row, column=4, value=stats['total_value'])
                customer_returns_sheet.cell(row=row, column=5, value=most_returned_product)
                customer_returns_sheet.cell(row=row, column=6, value=reasons_str)
                row += 1
        
        workbook.save(output)
        
        # Prepare file for download
        output.seek(0)
        
        # Return the Excel file
        return send_file(
            io.BytesIO(output.getvalue()),
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name=f'sales_report_{selected_date}.xlsx'
        )
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# OPTIMIZATION: Add cache management route for admins
@app.route('/admin/clear_cache')
def clear_cache():
    """Clear application cache - admin only"""
    if 'user_id' not in session or session.get('role') != 'admin':
        return jsonify({'error': 'Access denied'}), 403
    
    cache.clear()
    return jsonify({'success': True, 'message': 'Cache cleared successfully'})

# PWA Routes
@app.route('/static/manifest.json')
def serve_manifest():
    return send_file('static/manifest.json', mimetype='application/json')

@app.route('/static/sw.js')
def serve_service_worker():
    return send_file('static/sw.js', mimetype='application/javascript')

@app.route('/offline')
def offline():
    return render_template('offline.html')

if __name__ == '__main__':
    app.run(host='192.168.68.103', port=5001, debug=True)
