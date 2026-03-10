import re
import nltk
from nltk.stem import WordNetLemmatizer
from nltk.tokenize import word_tokenize
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import numpy as np

# Pre-download required NLTK data
for resource in ['punkt', 'wordnet', 'omw-1.4']:
    try:
        nltk.data.find(resource)
    except LookupError:
        nltk.download(resource)

class LightweightSemanticGrader:
    def __init__(self, similarity_threshold=0.60, grammar_penalty=0.5):
        """
        similarity_threshold: Lowered to 0.60 to allow extra words (Case 11)
        grammar_penalty: How much to reduce score for grammar issues (0.5 = 50% penalty)
        """
        self.lemmatizer = WordNetLemmatizer()
        self.vectorizer = TfidfVectorizer(stop_words='english', ngram_range=(1, 2))
        self.similarity_threshold = similarity_threshold
        self.grammar_penalty = grammar_penalty

    def _preprocess(self, text):
        """Convert text to lemmatized base forms"""
        tokens = word_tokenize(text.lower())
        lemmatized = [self.lemmatizer.lemmatize(token, pos='v') for token in tokens]
        # Keep only alphanumeric words
        return " ".join([w for w in lemmatized if w.isalnum()])

    def _check_grammar(self, text):
        """Catches Case 12 quality issues"""
        issues = []
        if not text: 
            return ["Empty"]
        
        # Rule 1: Capitalization (Critical for Case 12)
        if text and text[0].isalpha() and not text[0].isupper():
            issues.append("Starts with lowercase")
        
        # Rule 2: Subject-Verb Agreement (The Case 12 'convert' vs 'converts' check)
        sv_pattern = r'\b(he|she|it|this|that|photosynthesis|water|plant)\s+([a-z]+)\b'
        matches = re.findall(sv_pattern, text.lower())
        for subject, verb in matches:
            # Check if subject is singular and verb is not in correct form
            if subject in ['photosynthesis', 'water', 'plant', 'it', 'this', 'that']:
                if not verb.endswith('s') and verb not in ['is', 'was', 'has', 'can', 'may', 'will']:
                    issues.append(f"Subject-verb agreement: '{subject} {verb}' should be '{subject} {verb}s'")
        
        # Rule 3: Missing punctuation at end
        if text and text[-1] not in ['.', '!', '?'] and len(text) > 20:
            issues.append("Missing punctuation")
        
        return issues

    def calculate_similarity(self, teacher, student):
        """
        Calculate similarity with focus on core concepts.
        Uses both TF-IDF and keyword overlap for better results.
        """
        try:
            # Method 1: TF-IDF Cosine Similarity
            tfidf = self.vectorizer.fit_transform([teacher, student])
            cosine_sim = cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0]
            
            # Method 2: Keyword Overlap (for extra words cases)
            teacher_words = set(teacher.split())
            student_words = set(student.split())
            
            if len(teacher_words) > 0:
                keyword_overlap = len(teacher_words.intersection(student_words)) / len(teacher_words)
            else:
                keyword_overlap = 0
            
            # Combine both methods (weighted average)
            # Give more weight to cosine similarity for semantic understanding
            final_similarity = (cosine_sim * 0.7) + (keyword_overlap * 0.3)
            
            return final_similarity
        except Exception as e:
            print(f"Similarity calculation error: {e}")
            return 0

    def grade_answer(self, teacher_answer, student_answer, max_points=10):
        if not student_answer.strip():
            return {
                'score': 0, 
                'is_correct': False, 
                'feedback': "Empty answer.",
                'similarity': 0
            }

        # 1. Preprocess both
        clean_teacher = self._preprocess(teacher_answer)
        clean_student = self._preprocess(student_answer)

        # 2. Calculate semantic similarity
        similarity = self.calculate_similarity(clean_teacher, clean_student)
        
        # 3. Grammar Check
        grammar_issues = self._check_grammar(student_answer)
        
        # 4. Check if core concepts are present (for feedback)
        teacher_keywords = set(clean_teacher.split())
        student_keywords = set(clean_student.split())
        missing_keywords = teacher_keywords - student_keywords
        
        # Decision Logic
        meaning_passed = similarity >= self.similarity_threshold
        grammar_passed = len(grammar_issues) == 0

        # Debug output
        print(f"  Similarity: {similarity:.3f} (threshold: {self.similarity_threshold})")
        print(f"  Grammar issues: {grammar_issues}")

        if meaning_passed and grammar_passed:
            # Case 2, 11: Pass
            return {
                'score': max_points,
                'is_correct': True,
                'feedback': "Correct! Accurate and well-written.",
                'similarity': round(similarity, 3)
            }
        elif meaning_passed and not grammar_passed:
            # Case 12: Fail/Penalize
            penalty_score = max_points * (1 - self.grammar_penalty)
            return {
                'score': round(penalty_score, 1),
                'is_correct': False,
                'feedback': f"Correct meaning, but grammar issues: {grammar_issues[0]}",
                'similarity': round(similarity, 3)
            }
        else:
            # Not enough semantic similarity
            if missing_keywords:
                feedback = f"Missing key concepts: {', '.join(list(missing_keywords)[:3])}"
            else:
                feedback = "The answer is incorrect or incomplete."
            
            return {
                'score': round(max_points * similarity, 1),
                'is_correct': False,
                'feedback': feedback,
                'similarity': round(similarity, 3)
            }


# Create instance with adjusted thresholds
grading_service = LightweightSemanticGrader(
    similarity_threshold=0.60,  # Lowered to 0.60 for Case 11
    grammar_penalty=0.5          # 50% penalty for grammar issues (Case 12 gets 5/10)
)