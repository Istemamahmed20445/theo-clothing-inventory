#!/usr/bin/env python3
"""
Create simple PWA icons for THEO CLOTHING Inventory
"""
from PIL import Image, ImageDraw, ImageFont
import os

def create_icon(size, filename):
    # Create a simple icon with THEO text
    img = Image.new('RGB', (size, size), '#1e40af')
    draw = ImageDraw.Draw(img)
    
    # Try to use a font, fallback to default
    try:
        font_size = size // 4
        font = ImageFont.truetype("/System/Library/Fonts/Arial.ttf", font_size)
    except:
        font = ImageFont.load_default()
    
    # Draw "THEO" text
    text = "THEO"
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    
    x = (size - text_width) // 2
    y = (size - text_height) // 2
    
    draw.text((x, y), text, fill='white', font=font)
    
    # Save icon
    img.save(filename, 'PNG')
    print(f"Created {filename}")

def main():
    # Create icons directory
    os.makedirs('static/icons', exist_ok=True)
    
    # Create various icon sizes
    sizes = [16, 32, 72, 96, 128, 144, 152, 192, 384, 512]
    
    for size in sizes:
        filename = f'static/icons/icon-{size}x{size}.png'
        create_icon(size, filename)
    
    print("All PWA icons created successfully!")

if __name__ == "__main__":
    main()
