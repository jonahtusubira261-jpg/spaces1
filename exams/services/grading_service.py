# exams/services/grading_service.py

"""
Complete offline semantic grading service using all-MiniLM-L6-v2
No internet connections attempted - 100% offline mode
"""

import os
import sys
import re
import json
import warnings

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

# Fix Windows console encoding
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='ignore')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='ignore')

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

# Verify NLTK data exists locally
required_nltk = ['tokenizers/punkt', 'taggers/averaged_perceptron_tagger']
for resource in required_nltk:
    try:
        nltk.data.find(resource)
    except LookupError:
        print(f"Warning: NLTK resource {resource} not found locally.")
        print(f"Please run download_models.py first.")

class UniversalSemanticGrader:
    """
    Semantic grader that works completely offline
    Uses locally cached all-MiniLM-L6-v2 model
    """
    
    def __init__(self, similarity_threshold=0.70, grammar_penalty=0.4):
        self.similarity_threshold = similarity_threshold
        self.grammar_penalty = grammar_penalty
        
        # Try different possible model locations
        model_name = 'all-MiniLM-L6-v2'
        possible_paths = [
            os.path.join(MODELS_DIR, f'models--sentence-transformers--{model_name.replace("-", "--")}'),
            os.path.join(MODELS_DIR, model_name),
            os.path.join(MODELS_DIR, 'sentence-transformers', model_name),
        ]
        
        self.model = None
        
        # Attempt to load model from local cache only
        for model_path in possible_paths:
            if os.path.exists(model_path):
                try:
                    print(f"Found model at: {model_path}")
                    self.model = SentenceTransformer(
                        model_path,
                        cache_folder=MODELS_DIR,
                        local_files_only=True  # Critical: prevents online access
                    )
                    print("✓ Semantic grader initialized (all-MiniLM-L6-v2) - OFFLINE MODE")
                    break
                except Exception as e:
                    print(f"Failed to load from {model_path}: {e}")
                    continue
        
        # If model not found, try loading by name (should use cache)
        if self.model is None:
            try:
                print("Attempting to load by model name (using cache)...")
                self.model = SentenceTransformer(
                    model_name,
                    cache_folder=MODELS_DIR,
                    local_files_only=True
                )
                print("✓ Semantic grader initialized (all-MiniLM-L6-v2) - OFFLINE MODE")
            except Exception as e:
                print(f"✗ Failed to load model: {e}")
                print("  Running in fallback mode - using basic text matching only")
                self.model = None

    def _check_general_grammar(self, text):
        """Basic grammar checking using local NLTK"""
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
        if self.model:
            try:
                embeddings = self.model.encode([text1, text2])
                return float(util.cos_sim(embeddings[0], embeddings[1])[0][0])
            except Exception:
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
        key_words = set(word_tokenize(key_clean))
        student_words = set(word_tokenize(student_clean))
        
        if len(key_words) > 0:
            overlap = len(key_words.intersection(student_words))
            if overlap / len(key_words) >= 0.7:
                return True
        
        # Semantic similarity if model available
        if self.model:
            try:
                similarity = self._get_similarity(key_point, student_answer)
                if similarity >= 0.75:
                    return True
            except:
                pass
        
        return False

    def grade_answer(self, question, student_answer):
        """Main grading function"""
        if not student_answer or not student_answer.strip():
            return {
                'score': 0,
                'is_correct': False,
                'feedback': "No answer provided.",
                'similarity': 0,
                'needs_review': True,
                'details': {}
            }
        
        grading_type = question.grading_type
        
        # SINGLE ANSWER GRADING
        if grading_type == 'SINGLE':
            teacher_answer = question.reference_answer
            if not teacher_answer:
                return {
                    'score': 0,
                    'is_correct': False,
                    'feedback': "No reference answer provided.",
                    'similarity': 0,
                    'needs_review': True,
                    'details': {}
                }
            
            # Calculate similarity
            similarity = self._get_similarity(teacher_answer, student_answer)
            grammar_issues = self._check_general_grammar(student_answer)
            
            score = round(question.points * similarity, 1)
            is_correct = similarity >= self.similarity_threshold
            needs_review = similarity < 0.6 or len(grammar_issues) > 0
            
            if is_correct and grammar_issues:
                score = round(score * (1 - self.grammar_penalty), 1)
                feedback = f"Correct but {grammar_issues[0].lower()}"
            elif is_correct:
                feedback = "Correct!"
            else:
                feedback = "Incorrect"
            
            return {
                'score': score,
                'is_correct': is_correct,
                'feedback': feedback,
                'similarity': round(similarity, 3),
                'needs_review': needs_review,
                'confidence': round(similarity, 2),
                'details': {
                    'similarity': similarity,
                    'grammar_issues': grammar_issues
                }
            }
        
        # MULTIPLE ACCEPTABLE ANSWERS
        elif grading_type == 'MULTIPLE':
            if not question.acceptable_answers:
                return {
                    'score': 0,
                    'is_correct': False,
                    'feedback': "No acceptable answers provided.",
                    'similarity': 0,
                    'needs_review': True,
                    'details': {}
                }
            
            best_similarity = 0
            best_match = ""
            best_index = -1
            
            for idx, acc_answer in enumerate(question.acceptable_answers):
                similarity = self._get_similarity(acc_answer, student_answer)
                if similarity > best_similarity:
                    best_similarity = similarity
                    best_match = acc_answer
                    best_index = idx
            
            grammar_issues = self._check_general_grammar(student_answer)
            score = round(question.points * best_similarity, 1)
            is_correct = best_similarity >= self.similarity_threshold
            needs_review = best_similarity < 0.6 or len(grammar_issues) > 0
            
            if is_correct and grammar_issues:
                score = round(score * (1 - self.grammar_penalty), 1)
                feedback = f"Matches answer {best_index+1} but {grammar_issues[0].lower()}"
            elif is_correct:
                feedback = "Correct! Matches expected answer."
            else:
                feedback = "Doesn't match any acceptable answer"
            
            return {
                'score': score,
                'is_correct': is_correct,
                'feedback': feedback,
                'similarity': round(best_similarity, 3),
                'needs_review': needs_review,
                'confidence': round(best_similarity, 2),
                'details': {
                    'best_match': best_match[:100],
                    'best_match_index': best_index,
                    'similarity': best_similarity,
                    'grammar_issues': grammar_issues
                }
            }
        
        # KEY POINTS GRADING
        elif grading_type == 'KEY_POINTS':
            if not question.key_points:
                return {
                    'score': 0,
                    'is_correct': False,
                    'feedback': "No key points defined.",
                    'similarity': 0,
                    'needs_review': True,
                    'details': {}
                }
            
            earned_points = 0
            found_points = []
            missing_points = []
            point_details = []
            
            for kp in question.key_points:
                point_text = kp.get('point', '')
                point_value = kp.get('points', 1)
                found = self.key_point_found(point_text, student_answer)
                
                point_details.append({
                    'point': point_text,
                    'points': point_value,
                    'found': found
                })
                
                if found:
                    earned_points += point_value
                    found_points.append(point_text)
                else:
                    missing_points.append(point_text)
            
            total_possible = sum(kp.get('points', 1) for kp in question.key_points)
            percentage = (earned_points / total_possible) if total_possible > 0 else 0
            is_correct = earned_points >= question.minimum_points_to_pass
            needs_review = percentage < 0.7 or (is_correct and percentage < 0.9)
            
            if is_correct:
                if len(missing_points) == 0:
                    feedback = f"Excellent! You covered all {len(found_points)} key points."
                else:
                    feedback = f"Good! You covered {len(found_points)}/{len(question.key_points)} key points."
            else:
                feedback = f"Missing {len(missing_points)} key points: {', '.join(missing_points[:3])}"
            
            return {
                'score': earned_points,
                'is_correct': is_correct,
                'feedback': feedback,
                'similarity': round(percentage, 3),
                'needs_review': needs_review,
                'confidence': round(percentage, 2),
                'details': {
                    'earned_points': earned_points,
                    'total_possible': total_possible,
                    'found_points': found_points,
                    'missing_points': missing_points,
                    'point_details': point_details,
                    'percentage': percentage
                }
            }
        
        # COMBINATION GRADING
        elif grading_type == 'COMBINATION':
            if not question.required_items:
                return {
                    'score': 0,
                    'is_correct': False,
                    'feedback': "No required items defined.",
                    'similarity': 0,
                    'needs_review': True,
                    'details': {}
                }
            
            earned_points = 0
            items_found = []
            items_missing = []
            item_details = []
            
            for item in question.required_items:
                found = self.key_point_found(item, student_answer)
                item_details.append({
                    'item': item,
                    'found': found
                })
                if found:
                    earned_points += question.points_per_item
                    items_found.append(item)
                else:
                    items_missing.append(item)
            
            total_possible = len(question.required_items) * question.points_per_item
            percentage = earned_points / total_possible if total_possible > 0 else 0
            is_correct = earned_points >= question.minimum_points_to_pass
            needs_review = percentage < 0.8 or (is_correct and percentage < 0.9)
            
            if is_correct:
                if len(items_missing) == 0:
                    feedback = f"Perfect! You included all {len(items_found)} required items."
                else:
                    feedback = f"Good! You included {len(items_found)}/{len(question.required_items)} required items."
            else:
                feedback = f"Missing: {', '.join(items_missing[:3])}"
            
            return {
                'score': earned_points,
                'is_correct': is_correct,
                'feedback': feedback,
                'similarity': round(percentage, 3),
                'needs_review': needs_review,
                'confidence': round(percentage, 2),
                'details': {
                    'earned_points': earned_points,
                    'total_possible': total_possible,
                    'items_found': items_found,
                    'items_missing': items_missing,
                    'item_details': item_details,
                    'percentage': percentage
                }
            }
        
        # UNKNOWN GRADING TYPE
        return {
            'score': 0,
            'is_correct': False,
            'feedback': f"Unknown grading type: {grading_type}",
            'similarity': 0,
            'needs_review': True,
            'details': {}
        }


# ============================================
# Initialize the global grading service
# ============================================

print("\n" + "="*50)
print("INITIALIZING SEMANTIC GRADER (OFFLINE MODE)")
print("="*50)

grading_service = UniversalSemanticGrader(
    similarity_threshold=0.70,
    grammar_penalty=0.4
)

print("="*50 + "\n")