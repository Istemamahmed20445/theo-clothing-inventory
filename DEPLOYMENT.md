# 🚀 THEO CLOTHING Inventory System - Deployment Guide

## 📋 Prerequisites

### For Local Development:
- Python 3.8+
- Firebase project with Firestore enabled
- Firebase service account key

### For Render Deployment:
- GitHub repository
- Render account
- Firebase project (same as local)

## 🔧 Environment Variables

Set these in Render dashboard:

```
FIREBASE_CREDENTIALS_JSON=<your-firebase-service-account-json>
DEBUG=False
PORT=5001
```

## 🚀 Deployment Steps

### 1. GitHub Setup
```bash
git init
git add .
git commit -m "Initial commit - THEO CLOTHING Inventory System"
git remote add origin https://github.com/YOUR_USERNAME/theo-inventory.git
git push -u origin main
```

### 2. Render Setup
1. Go to [render.com](https://render.com)
2. Sign up/Login
3. Click "New +" → "Web Service"
4. Connect your GitHub repository
5. Configure:
   - **Name**: `theo-clothing-inventory`
   - **Environment**: `Python 3`
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `python app_production.py`
   - **Plan**: Choose based on needs ($7-25/month)

### 3. Environment Variables in Render
Add these in Render dashboard → Environment:
```
FIREBASE_CREDENTIALS_JSON={"type":"service_account","project_id":"your-project"...}
DEBUG=False
PORT=5001
```

### 4. Custom Domain (Optional)
- Add your domain in Render dashboard
- Update DNS records
- SSL certificate is automatic

## 📊 Performance Features

This deployment includes:
- ✅ Intelligent caching system
- ✅ Optimized database queries
- ✅ Fast Excel generation
- ✅ Production-ready configuration
- ✅ Automatic scaling

## 💰 Cost Estimation

- **Render Starter**: $7/month (always-on, 512MB RAM)
- **Render Standard**: $25/month (2GB RAM, better performance)
- **Domain**: $10-15/year (optional)
- **Firebase**: Free tier usually sufficient

## 🔒 Security

- Firebase handles authentication and data security
- Environment variables protect sensitive data
- HTTPS enabled automatically
- User roles and permissions included

## 📱 Access URLs

After deployment:
- **Render URL**: `https://theo-clothing-inventory.onrender.com`
- **Custom Domain**: `https://inventory.yourcompany.com` (if configured)

## 🆘 Support

For issues:
1. Check Render logs
2. Verify environment variables
3. Test Firebase connection
4. Review GitHub repository

## 📈 Monitoring

- Render provides built-in monitoring
- Check dashboard for uptime and performance
- Set up alerts for downtime
