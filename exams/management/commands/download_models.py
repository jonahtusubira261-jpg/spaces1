# download_models.py

import os
import sys
import ssl
import nltk
from sentence_transformers import SentenceTransformer

# Fix Windows console encoding
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='ignore')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='ignore')

# Get current directory
current_dir = os.path.dirname(os.path.abspath(__file__))
print(f"Current directory: {current_dir}")

# Create directories
models_dir = os.path.join(current_dir, 'sentence_transformers')
nltk_dir = os.path.join(current_dir, 'nltk_data')

os.makedirs(models_dir, exist_ok=True)
os.makedirs(nltk_dir, exist_ok=True)

print(f"Models will be saved to: {models_dir}")
print(f"NLTK data will be saved to: {nltk_dir}")
print("-" * 50)

# Download sentence transformer model
print("Downloading all-MiniLM-L6-v2 model...")
print("(This may take a few minutes, model size ~80MB)")
try:
    # Set cache directory
    os.environ['SENTENCE_TRANSFORMERS_HOME'] = models_dir
    
    # Download model
    model = SentenceTransformer('all-MiniLM-L6-v2', cache_folder=models_dir)
    print("✓ Model downloaded successfully!")
except Exception as e:
    print(f"✗ Error downloading model: {e}")

print("-" * 50)

# Download NLTK data
print("Downloading NLTK data...")

# Add nltk data path
if nltk_dir not in nltk.data.path:
    nltk.data.path.append(nltk_dir)

# Download required NLTK resources
resources = ['punkt', 'averaged_perceptron_tagger']

for resource in resources:
    print(f"Downloading {resource}...")
    try:
        nltk.download(resource, download_dir=nltk_dir, quiet=False)
        print(f"✓ {resource} downloaded")
    except Exception as e:
        print(f"✗ Error downloading {resource}: {e}")

print("-" * 50)
print("All downloads complete!")
print(f"\nModel location: {models_dir}")
print(f"NLTK location: {nltk_dir}")
print("\nTo use these models in your Django app,")
print("make sure these folders are in your project root.")