# exams/services/grading_service.py

"""
Complete offline semantic grading service using all-MiniLM-L6-v2
With LAZY LOADING - model only loads when first needed
"""

import os
import sys
import re
import json
import warnings
from functools import lru_cache

# ============================================
# FORCE COMPLETE OFFLINE MODE - MUST BE FIRST!
# ============================================

# Disable all online checks and downloads
os.environ['HF_HUB_OFFLINE'] = '1'                    # HuggingFace Hub offline mode
os.environ['TRANSFORMERS_OFFLINE'] = '1'              # Transformers offline mode
os.environ['HF_DATASETS_OFFLINE'] = '1'                # Datasets offline mode
os.environ['SENTENCE_TRANSFORMERS_HOME'] = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 
    'sentence_transformers'
)
os.environ['NLTK_DATA'] = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 
    'nltk_data'
)

# Suppress HuggingFace warnings about offline mode
warnings.filterwarnings("ignore", message=".*offline mode.*")
warnings.filterwarnings("ignore", message=".*unauthenticated requests.*")

# DO NOT reassign sys.stdout - it causes issues with ASGI servers
# Just use normal print statements

# ============================================
# Now import everything
# ============================================

import nltk
from nltk.tokenize import word_tokenize
from sentence_transformers import SentenceTransformer, util
import numpy as np

# Get project paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
MODELS_DIR = os.path.join(BASE_DIR, 'sentence_transformers')
NLTK_DATA_DIR = os.path.join(BASE_DIR, 'nltk_data')

# Add NLTK data path
if NLTK_DATA_DIR not in nltk.data.path:
    nltk.data.path.append(NLTK_DATA_DIR)

# Verify NLTK data exists locally (but don't block startup)
try:
    nltk.data.find('tokenizers/punkt')
    nltk.data.find('taggers/averaged_perceptron_tagger')
    NLTK_AVAILABLE = True
except LookupError:
    NLTK_AVAILABLE = False
    print("⚠️ NLTK data not found locally. Run download_models.py first.")

class UniversalSemanticGrader:
    """
    Semantic grader that works completely offline
    Uses LAZY LOADING - model only loads when first needed
    """
    
    def __init__(self, similarity_threshold=0.70, grammar_penalty=0.4):
        self.similarity_threshold = similarity_threshold
        self.grammar_penalty = grammar_penalty
        self._model = None  # Model starts as None - NOT LOADED YET!
        self._model_loading_attempted = False
        
    @property
    def model(self):
        """Lazy load the model only when first accessed"""
        if self._model is None and not self._model_loading_attempted:
            self._load_model()
        return self._model
    
    def _load_model(self):
        """Actually load the model (called on first use)"""
        self._model_loading_attempted = True
        print("\n" + "="*50)
        print("🔧 FIRST USE: Loading AI model (this happens only once)")
        print("="*50)
        
        # Try different possible model locations
        model_name = 'all-MiniLM-L6-v2'
        possible_paths = [
            os.path.join(MODELS_DIR, f'models--sentence-transformers--{model_name.replace("-", "--")}'),
            os.path.join(MODELS_DIR, model_name),
            os.path.join(MODELS_DIR, 'sentence-transformers', model_name),
            os.path.join(MODELS_DIR, 'models--sentence-transformers--all-MiniLM-L6-v2'),
        ]
        
        # Attempt to load model from local cache only
        for model_path in possible_paths:
            if os.path.exists(model_path):
                try:
                    print(f"Found model at: {model_path}")
                    self._model = SentenceTransformer(
                        model_path,
                        cache_folder=MODELS_DIR,
                        local_files_only=True  # Critical: prevents online access
                    )
                    print("✅ Semantic model loaded successfully - OFFLINE MODE")
                    break
                except Exception as e:
                    print(f"Failed to load from {model_path}: {e}")
                    continue
        
        # If model not found, try loading by name (should use cache)
        if self._model is None:
            try:
                print("Attempting to load by model name (using cache)...")
                self._model = SentenceTransformer(
                    model_name,
                    cache_folder=MODELS_DIR,
                    local_files_only=True
                )
                print("✅ Semantic model loaded successfully - OFFLINE MODE")
            except Exception as e:
                print(f"❌ Failed to load model: {e}")
                print("   Running in fallback mode - using basic text matching only")
                self._model = None
        
        print("="*50 + "\n")

    def _check_general_grammar(self, text):
        """Basic grammar checking using local NLTK"""
        if not NLTK_AVAILABLE:
            return []  # Skip grammar checks if NLTK not available
            
        issues = []
        if not text or not text.strip():
            return ["Empty answer"]
        
        # Basic punctuation checks
        if text[0].isalpha() and not text[0].isupper():
            issues.append("Start with capital letter")
        if text[-1] not in ['.', '!', '?'] and len(text) > 20:
            issues.append("Add closing punctuation")
        
        # Use NLTK for basic grammar (if available)
        try:
            tokens = word_tokenize(text)
            tagged = nltk.pos_tag(tokens)
            
            # Check for basic subject-verb issues
            for i in range(len(tagged) - 1):
                word, tag = tagged[i]
                next_word, next_tag = tagged[i+1]
                
                if tag in ['NN', 'NNP'] and next_tag in ['VB', 'VBP']:
                    if next_word.lower() not in ['is', 'are', 'was', 'were']:
                        issues.append(f"Check '{word} {next_word}'")
            
        except Exception as e:
            # Silently fail on NLTK errors
            pass
            
        return issues

    def _simple_text_similarity(self, text1, text2):
        """Fallback method when model isn't available"""
        if not text1 or not text2:
            return 0.0
            
        # Convert to lowercase and split
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())
        
        if not words1 or not words2:
            return 0.0
        
        # Calculate Jaccard similarity
        intersection = words1.intersection(words2)
        union = words1.union(words2)
        
        return len(intersection) / len(union) if union else 0.0

    def _get_similarity(self, text1, text2):
        """Get semantic similarity between two texts"""
        if self.model:  # This triggers lazy loading if needed
            try:
                embeddings = self.model.encode([text1, text2])
                return float(util.cos_sim(embeddings[0], embeddings[1])[0][0])
            except Exception as e:
                print(f"Model inference error: {e}, using fallback")
                return self._simple_text_similarity(text1, text2)
        else:
            return self._simple_text_similarity(text1, text2)

    def key_point_found(self, key_point, student_answer):
        """Check if a key point is present in student answer"""
        key_clean = key_point.lower().strip()
        student_clean = student_answer.lower().strip()
        
        # Direct substring match
        if key_clean in student_clean:
            return True
        
        # Word overlap check
        try:
            key_words = set(word_tokenize(key_clean))
            student_words = set(word_tokenize(student_clean))
            
            if len(key_words) > 0:
                overlap = len(key_words.intersection(student_words))
                if overlap / len(key_words) >= 0.7:
                    return True
        except:
            pass  # Fall through to semantic similarity
        
        # Semantic similarity if model available
        if self.model:  # This triggers lazy loading if needed
            try:
                similarity = self._get_similarity(key_point, student_answer)
                if similarity >= 0.75:
                    return True
            except:
                pass
        
        return False

    
    def grade_answer(self, question, student_answer):
        """
        Grade text answer against expected answers bank
        Handles multiple answers separated by '---'
        """
        if not student_answer or not student_answer.strip():
            return {
                'score': 0,
                'is_correct': False,
                'feedback': "No answer provided.",
                'details': {
                    'exact_count': 0,
                    'partial_count': 0,
                    'required': question.answers_required
                }
            }
        
        # Split student answer into individual answers (if multiple)
        if '---' in student_answer:
            student_answers = [ans.strip() for ans in student_answer.split('---') if ans.strip()]
        else:
            student_answers = [student_answer.strip()]
        
        expected_answers = question.expected_answers
        if not expected_answers:
            return {
                'score': 0,
                'is_correct': False,
                'feedback': "No expected answers provided.",
                'details': {}
            }
        
        # Convert to lowercase for matching
        student_lower = [ans.lower() for ans in student_answers]
        expected_lower = [exp.lower() for exp in expected_answers]
        
        # Track matches
        exact_matches = []
        partial_matches = []
        
        for student_ans in student_lower:
            # Check for exact matches first
            if student_ans in expected_lower:
                exact_matches.append(student_ans)
                continue
            
            # Check for partial matches
            student_words = set(student_ans.split())
            best_match = None
            best_similarity = 0
            
            for expected in expected_lower:
                expected_words = set(expected.split())
                if student_words and expected_words:
                    overlap = len(student_words.intersection(expected_words))
                    similarity = overlap / len(expected_words)
                    if similarity >= 0.7 and similarity > best_similarity:
                        best_similarity = similarity
                        best_match = expected
            
            if best_match:
                partial_matches.append(best_match)
        
        # Calculate score
        answers_required = question.answers_required
        points_per_answer = question.points_per_answer
        
        exact_count = len(exact_matches)
        partial_count = len(partial_matches)
        total_found = exact_count + partial_count
        
        earned_points = min(total_found, answers_required) * points_per_answer
        max_points = answers_required * points_per_answer
        
        is_correct = total_found >= answers_required
        
        # Generate feedback
        if is_correct:
            if exact_count >= answers_required:
                feedback = f"Excellent! You provided {exact_count} correct answers."
            else:
                feedback = f"Good! You provided {exact_count} exact matches and {partial_count} partial matches (needed {answers_required})."
        else:
            feedback = f"You provided {exact_count} exact matches and {partial_count} partial matches, but {answers_required} were required."
        
        return {
            'score': earned_points,
            'max_points': max_points,
            'is_correct': is_correct,
            'feedback': feedback,
            'details': {
                'exact_count': exact_count,
                'partial_count': partial_count,
                'total_found': total_found,
                'required': answers_required,
                'exact_matches': exact_matches,
                'partial_matches': partial_matches
            }
        }



# ============================================
# Initialize the global grading service (LAZY LOADING)
# ============================================

print("\n" + "="*50)
print("📝 SEMANTIC GRADER SERVICE INITIALIZED")
print("⚡ Model will load on FIRST USE only")
print("="*50)

grading_service = UniversalSemanticGrader(
    similarity_threshold=0.70,
    grammar_penalty=0.4
)

print("✅ Grader service ready (model NOT loaded yet)")
print("="*50 + "\n")