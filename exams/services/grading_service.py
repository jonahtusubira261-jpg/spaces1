import re
import nltk
from fuzzywuzzy import fuzz
from nltk.tokenize import word_tokenize, sent_tokenize
from nltk.corpus import stopwords
from nltk.stem import WordNetLemmatizer

# Ensure required NLTK data
try:
    nltk.data.find('tokenizers/punkt_tab')
except LookupError:
    nltk.download('punkt_tab')
try:
    nltk.data.find('corpora/stopwords')
except LookupError:
    nltk.download('stopwords')
try:
    nltk.data.find('taggers/averaged_perceptron_tagger_eng')
except LookupError:
    nltk.download('averaged_perceptron_tagger_eng')
try:
    nltk.data.find('corpora/wordnet')
except LookupError:
    nltk.download('wordnet')


class StrictGradingService:
    """
    Grades student answers against teacher's reference.
    Requires all important keywords to be present.
    Grammar and spelling are checked with strict rules.
    """

    def __init__(self, keyword_threshold=90, grammar_penalty=25):
        self.keyword_threshold = keyword_threshold
        self.grammar_penalty = grammar_penalty
        self.stop_words = set(stopwords.words('english'))
        self.lemmatizer = WordNetLemmatizer()
        # Common grammar patterns that should be penalized
        self.bad_grammar_patterns = [
            (r'\b\w+ (is|are|was|were) \w+ing\b', 'Check verb form'),
            (r'\b(he|she|it) \w+[^s]\b', 'Subject-verb agreement'),
            (r'\b(they|we) \w+s\b', 'Subject-verb agreement'),
        ]

    def lemmatize_words(self, text):
        """Convert words to base form"""
        words = word_tokenize(text.lower())
        lemmas = [self.lemmatizer.lemmatize(word, pos='v') for word in words]
        return ' '.join(lemmas)

    def extract_keywords(self, text):
        """Extract important content words from teacher's answer"""
        words = word_tokenize(text.lower())
        lemmas = [self.lemmatizer.lemmatize(w, pos='v') for w in words]
        keywords = [w for w in lemmas if w not in self.stop_words and len(w) > 3]
        return list(set(keywords))

    def check_keywords_present(self, student_text, required_keywords):
        """Check if all required keywords are present with fuzzy matching"""
        student_lemmatized = self.lemmatize_words(student_text)
        student_lower = student_text.lower()
        present_count = 0
        missing = []

        for kw in required_keywords:
            if kw in student_lemmatized:
                present_count += 1
            else:
                best = 0
                for word in student_lower.split():
                    ratio = fuzz.ratio(kw, word)
                    if ratio > best:
                        best = ratio
                if best >= 85:
                    present_count += 1
                else:
                    missing.append(kw)

        total = len(required_keywords)
        if total == 0:
            return 100, []
        percent = (present_count / total) * 100
        return percent, missing

    def check_grammar_spelling(self, student_text):
        """
        Comprehensive grammar and spelling check.
        Returns (has_critical_issues, issues_list, severity_score)
        """
        issues = []
        severity = 0  # 0-100, higher means more severe grammar issues
        
        # Check 1: Subject-verb agreement for common patterns
        sentences = sent_tokenize(student_text)
        for sent in sentences:
            words = word_tokenize(sent)
            if len(words) < 2:
                continue
            
            # Get POS tags
            pos_tags = nltk.pos_tag(words)
            
            # Look for subject-verb agreement errors
            for i, (word, tag) in enumerate(pos_tags):
                if tag.startswith('VB'):  # This is a verb
                    # Check preceding word for subject
                    if i > 0:
                        prev_word, prev_tag = pos_tags[i-1]
                        # If subject is he/she/it and verb doesn't end in 's'
                        if prev_word.lower() in ['he', 'she', 'it', 'the', 'this']:
                            if not word.endswith('s') and tag == 'VBP':
                                issues.append(f"Subject-verb agreement: '{prev_word} {word}'")
                                severity += 15
                        # If subject is they/we and verb ends in 's'
                        elif prev_word.lower() in ['they', 'we', 'these', 'those']:
                            if word.endswith('s') and tag == 'VBZ':
                                issues.append(f"Subject-verb agreement: '{prev_word} {word}'")
                                severity += 15
        
        # Check 2: Verb tense consistency
        try:
            pos_tags = nltk.pos_tag(word_tokenize(student_text))
            verbs = [(word, tag) for word, tag in pos_tags if tag.startswith('VB')]
            
            # Check if tenses are mixed inappropriately
            tenses = [tag for _, tag in verbs]
            if len(set(tenses)) > 2:  # Too many different tenses
                issues.append("Inconsistent verb tenses")
                severity += 20
        except:
            pass
        
        # Check 3: Basic sentence structure
        sentences = sent_tokenize(student_text)
        for sent in sentences:
            # Check if sentence starts with capital letter (basic writing rule)
            if sent and sent[0].isalpha() and not sent[0].isupper():
                issues.append("Missing capital letter at start of sentence")
                severity += 5
            
            # Check if sentence ends with punctuation
            if sent and sent[-1] not in ['.', '!', '?']:
                issues.append("Missing punctuation at end of sentence")
                severity += 5
        
        # Check 4: Spelling - only flag critical errors
        words = word_tokenize(student_text.lower())
        common_words = set(['the', 'and', 'for', 'you', 'are', 'can', 'was', 'were', 'have', 'has', 'had'])
        
        for word in words:
            if len(word) > 5 and word not in common_words:
                # This is a simplistic check - in production you'd use a proper dictionary
                # For now, we'll only flag if word looks like it has repeated letters or odd patterns
                if re.search(r'(.)\1{2,}', word):  # Three+ repeated letters
                    issues.append(f"Possible spelling: '{word}'")
                    severity += 10
        
        # Determine if issues are critical (severity > 30)
        has_critical_issues = severity >= 30
        
        return has_critical_issues, issues, severity

    def grade_answer(self, teacher_answer, student_answer, max_points=10):
        """
        Grade student answer.
        Returns score, is_correct, feedback.
        """
        if not student_answer or student_answer.strip() == "":
            return {
                'score': 0,
                'is_correct': False,
                'feedback': "No answer provided.",
                'similarity_score': 0,
                'details': {}
            }

        # Extract keywords and check coverage
        required_keywords = self.extract_keywords(teacher_answer)
        keyword_pct, missing = self.check_keywords_present(student_answer, required_keywords)

        # Check grammar and spelling
        has_critical_grammar, grammar_issues, grammar_severity = self.check_grammar_spelling(student_answer)

        # Calculate final score and correctness
        if keyword_pct >= self.keyword_threshold:
            if has_critical_grammar:
                # Keywords present but critical grammar issues
                is_correct = False
                # Deduct points based on grammar severity
                deduction = min(self.grammar_penalty, grammar_severity)
                similarity_score = max(keyword_pct - deduction, 60)  # Never go below 60%
                score = round((similarity_score / 100) * max_points, 1)
                
                if grammar_issues:
                    feedback = f"Keywords present but grammar needs improvement: {grammar_issues[0]}"
                else:
                    feedback = "Keywords present but grammar issues detected."
            else:
                # Perfect! Keywords present and grammar good
                is_correct = True
                similarity_score = keyword_pct
                score = max_points
                feedback = "Correct! All key concepts covered with good grammar."
        else:
            # Missing keywords
            is_correct = False
            similarity_score = keyword_pct
            score = round((keyword_pct / 100) * max_points, 1)
            if missing:
                feedback = f"Missing key terms: {', '.join(missing[:3])}."
            else:
                feedback = "Answer does not cover required concepts."

        return {
            'score': score,
            'is_correct': is_correct,
            'feedback': feedback,
            'similarity_score': round(similarity_score, 1),
            'details': {
                'keyword_coverage': round(keyword_pct, 1),
                'missing_keywords': missing,
                'grammar_issues': grammar_issues,
                'grammar_severity': grammar_severity
            }
        }


# Create singleton instance
grading_service = StrictGradingService(keyword_threshold=90, grammar_penalty=25)