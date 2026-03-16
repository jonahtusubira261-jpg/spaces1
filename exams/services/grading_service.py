# exams/services/semantic_grader.py

import re
import nltk
import ssl
from sentence_transformers import SentenceTransformer, util
from nltk.tokenize import word_tokenize
import numpy as np

# Fix SSL certificate issue for NLTK download
try:
    _create_unverified_https_context = ssl._create_unverified_context
except AttributeError:
    pass
else:
    ssl._create_default_https_context = _create_unverified_https_context

# Download required NLTK data once (if not already downloaded)
def ensure_nltk_data():
    resources = ['punkt', 'averaged_perceptron_tagger']
    for resource in resources:
        try:
            if resource == 'punkt':
                nltk.data.find('tokenizers/punkt')
            else:
                nltk.data.find(f'taggers/{resource}')
        except LookupError:
            nltk.download(resource, quiet=True)

ensure_nltk_data()

class UniversalSemanticGrader:
    """
    Universal grader using Sentence Transformers for semantic understanding
    and NLTK for grammar checking.
    Supports hybrid grading types: SINGLE, MULTIPLE, KEY_POINTS, COMBINATION
    """
    
    def __init__(self, similarity_threshold=0.70, grammar_penalty=0.4):
        """
        Initialize the grader with the sentence transformer model.
        
        Args:
            similarity_threshold: Minimum similarity score to consider correct (0.0-1.0)
            grammar_penalty: Penalty multiplier for grammar issues (0.0-1.0)
        """
        # 'all-MiniLM-L6-v2' is fast, lightweight (~80MB), and very accurate
        self.model = SentenceTransformer('paraphrase-MiniLM-L3-v2')
        self.similarity_threshold = similarity_threshold
        self.grammar_penalty = grammar_penalty
        print("✅ Semantic grader initialized (paraphrase-MiniLM-L3-v2)")

    def _check_general_grammar(self, text):
        """
        Universal Grammar Engine: Uses Part-of-Speech tagging to find 
        errors regardless of the subject matter.
        
        Args:
            text: Student's answer text
            
        Returns:
            List of grammar issues found
        """
        issues = []
        if not text: 
            return ["Empty"]
        
        # Basic mechanics
        if text[0].isalpha() and not text[0].isupper():
            issues.append("Sentence must start with a capital letter.")
        
        if text[-1] not in ['.', '!', '?'] and len(text) > 20:
            issues.append("Missing closing punctuation.")
        
        try:
            tokens = word_tokenize(text)
            tagged = nltk.pos_tag(tokens)

            # Check subject-verb agreement
            for i in range(len(tagged) - 1):
                word, tag = tagged[i]
                next_word, next_tag = tagged[i+1]

                # Rule: Singular Subject (NN) must have a Singular Verb (VBZ)
                # Catching: "The cell divide" -> "The cell divides"
                if tag in ['NN', 'NNP'] or word.lower() in ['it', 'he', 'she', 'photosynthesis', 'water']:
                    # VB is base form (divide), VBP is non-3rd person present
                    if next_tag in ['VB', 'VBP']:
                        if next_word.lower() not in ['can', 'will', 'must', 'may', 'shall', 'could', 'would']:
                            issues.append(f"Subject-verb agreement: '{word} {next_word}'")

            # Check for run-on sentences (too many clauses without punctuation)
            if len(tokens) > 25 and ',' not in text and 'and' not in text:
                issues.append("Consider breaking this into shorter sentences.")
                
        except Exception as e:
            print(f"Grammar check warning: {e}")
        
        return issues

    def key_point_found(self, key_point, student_answer):
        """
        Check if a key point is present in the student's answer using multiple methods.
        
        Args:
            key_point: The key point text to look for
            student_answer: The student's answer
            
        Returns:
            Boolean indicating if the key point was found
        """
        # Clean both texts
        key_clean = key_point.lower()
        student_clean = student_answer.lower()
        
        # Method 1: Direct substring match
        if key_clean in student_clean:
            return True
        
        # Method 2: Word-by-word matching for key phrases
        key_words = set(word_tokenize(key_clean))
        student_words = set(word_tokenize(student_clean))
        
        # If most key words are present, consider it found
        if len(key_words) > 0:
            overlap = len(key_words.intersection(student_words))
            if overlap / len(key_words) >= 0.7:  # 70% keyword match
                return True
        
        # Method 3: Semantic similarity for the key point
        try:
            embeddings = self.model.encode([key_point, student_answer])
            similarity = util.cos_sim(embeddings[0], embeddings[1]).item()
            if similarity >= 0.75:  # High semantic similarity
                return True
        except:
            pass
        
        return False

    def grade_answer(self, question, student_answer):
        """
        Grade a student answer based on the question's grading type.
        
        Args:
            question: The Question object with grading configuration
            student_answer: The student's text answer
            
        Returns:
            Dictionary with score, feedback, and details
        """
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
        
        # ============================================================
        # TYPE 1: SINGLE Correct Answer
        # ============================================================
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
            
            # Semantic similarity
            embeddings = self.model.encode([teacher_answer, student_answer])
            similarity = util.cos_sim(embeddings[0], embeddings[1]).item()
            
            # Grammar check
            grammar_issues = self._check_general_grammar(student_answer)
            
            score = round(question.points * similarity, 1)
            is_correct = similarity >= self.similarity_threshold
            needs_review = similarity < 0.6 or len(grammar_issues) > 0
            
            # Apply grammar penalty if needed
            if is_correct and grammar_issues:
                score = round(score * (1 - self.grammar_penalty), 1)
                feedback = f"Correct meaning but {grammar_issues[0].lower()}"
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
        
        # ============================================================
        # TYPE 2: MULTIPLE Acceptable Answers
        # ============================================================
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
            
            # Compare with each acceptable answer
            for idx, acc_answer in enumerate(question.acceptable_answers):
                embeddings = self.model.encode([acc_answer, student_answer])
                similarity = util.cos_sim(embeddings[0], embeddings[1]).item()
                
                if similarity > best_similarity:
                    best_similarity = similarity
                    best_match = acc_answer
                    best_index = idx
            
            # Grammar check
            grammar_issues = self._check_general_grammar(student_answer)
            
            score = round(question.points * best_similarity, 1)
            is_correct = best_similarity >= self.similarity_threshold
            needs_review = best_similarity < 0.6 or len(grammar_issues) > 0
            
            # Apply grammar penalty if needed
            if is_correct and grammar_issues:
                score = round(score * (1 - self.grammar_penalty), 1)
                feedback = f"Matches answer {best_index+1} but {grammar_issues[0].lower()}"
            elif is_correct:
                feedback = f"Correct! Matches expected answer."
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
        
        # ============================================================
        # TYPE 3: KEY_POINTS (Rubric-based)
        # ============================================================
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
            
            # Calculate percentage
            total_possible = sum(kp.get('points', 1) for kp in question.key_points)
            percentage = (earned_points / total_possible) if total_possible > 0 else 0
            
            is_correct = earned_points >= question.minimum_points_to_pass
            needs_review = percentage < 0.7 or (is_correct and percentage < 0.9)
            
            # Generate feedback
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
        
        # ============================================================
        # TYPE 4: COMBINATION (Multiple items, order independent)
        # ============================================================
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
            
            # Generate feedback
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
        
        # Default fallback for unknown grading type
        return {
            'score': 0,
            'is_correct': False,
            'feedback': f"Unknown grading type: {grading_type}",
            'similarity': 0,
            'needs_review': True,
            'details': {}
        }


# Create singleton instance
grading_service = UniversalSemanticGrader(
    similarity_threshold=0.70,  # 70% semantic similarity required
    grammar_penalty=0.4          # 40% penalty for grammar issues
)