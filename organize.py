import os
import shutil
import glob

def main():
    # 1. Create photos directory if not exists
    photos_dir = "photos"
    if not os.path.exists(photos_dir):
        os.makedirs(photos_dir)
        print(f"Created directory: {photos_dir}")
    else:
        print(f"Directory already exists: {photos_dir}")

    # 2. Find all png files in the root and move them to photos/
    png_files = glob.glob("*.png")
    if not png_files:
        print("No PNG files found in the root directory.")
    else:
        print(f"Found {len(png_files)} PNG files to move.")
        for file_path in png_files:
            dest_path = os.path.join(photos_dir, file_path)
            try:
                shutil.move(file_path, dest_path)
                print(f"Moved: {file_path} -> {dest_path}")
            except Exception as e:
                print(f"Error moving {file_path}: {e}")

    # 3. Create caption.txt with placeholder if it doesn't exist
    caption_file = "caption.txt"
    if not os.path.exists(caption_file):
        default_caption = "Secure your family's future with our comprehensive insurance solutions. Protect what matters most to you! 🛡️💼 #Insurance #Safety #Kavach #FamilyFirst"
        with open(caption_file, "w", encoding="utf-8") as f:
            f.write(default_caption)
        print(f"Created {caption_file} with default caption.")
    else:
        print(f"{caption_file} already exists.")

if __name__ == "__main__":
    main()
