# exams/management/commands/download_ai_models.py

import os
from django.core.management.base import BaseCommand
from django.conf import settings
from sentence_transformers import SentenceTransformer
import nltk

class Command(BaseCommand):
    help = 'Download AI models for offline use'

    def handle(self, *args, **options):
        self.stdout.write("📥 Downloading AI models for offline use...")
        
        # Download sentence transformer model
        model_name = 'all-MiniLM-L6-v2'
        model_cache_dir = os.path.join(settings.BASE_DIR, 'sentence_transformers')
        os.makedirs(model_cache_dir, exist_ok=True)
        
        os.environ['SENTENCE_TRANSFORMERS_HOME'] = model_cache_dir
        
        self.stdout.write(f"Downloading {model_name}...")
        model = SentenceTransformer(model_name, cache_folder=model_cache_dir)
        self.stdout.write(self.style.SUCCESS(f"✅ Model saved to {model_cache_dir}"))
        
        # Download NLTK data
        nltk_data_dir = os.path.join(settings.BASE_DIR, 'nltk_data')
        os.makedirs(nltk_data_dir, exist_ok=True)
        
        if nltk_data_dir not in nltk.data.path:
            nltk.data.path.append(nltk_data_dir)
        
        resources = ['punkt', 'averaged_perceptron_tagger']
        for resource in resources:
            self.stdout.write(f"Downloading NLTK {resource}...")
            nltk.download(resource, download_dir=nltk_data_dir, quiet=False)
        
        self.stdout.write(self.style.SUCCESS(f"✅ NLTK data saved to {nltk_data_dir}"))
        
        self.stdout.write(self.style.SUCCESS("\n🎉 All models downloaded successfully!"))
        self.stdout.write("The app will now run completely offline.")