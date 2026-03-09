#!/usr/bin/env python
"""
Test script for the strict grading service.
Run with: python test_grading.py
"""

import sys
import os

# Add project to path if needed
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import our grading service
from exams.services.grading_service import StrictGradingService

def print_result(teacher, student, result):
    """Pretty print grading results"""
    print("\n" + "="*60)
    print("TEACHER'S ANSWER:")
    print(f"  {teacher}")
    print("\nSTUDENT'S ANSWER:")
    print(f"  {student}")
    print("\n" + "-"*40)
    print(f"✅ CORRECT: {result['is_correct']}")
    print(f"📊 SIMILARITY: {result['similarity_score']}%")
    print(f"🎯 SCORE: {result['score']}/10")
    print(f"💬 FEEDBACK: {result['feedback']}")
    
    if 'details' in result and result['details']:
        print("\n📋 DETAILED BREAKDOWN:")
        details = result['details']
        
        if 'keyword_coverage' in details:
            print(f"  • Keyword coverage: {details['keyword_coverage']}%")
        
        if 'missing_keywords' in details and details['missing_keywords']:
            print(f"    Missing: {details['missing_keywords']}")
        
        if 'grammar_issues' in details and details['grammar_issues']:
            print(f"  • Grammar issues: {details['grammar_issues']}")
    
    print("="*60)

def main():
    """Run test cases"""
    print("🧪 TESTING STRICT GRADING SERVICE")
    print("="*60)
    
    # Initialize the service with custom parameters
    # keyword_threshold: % of keywords that must be present (default 90)
    # grammar_penalty: points deducted for grammar issues (default 15)
    grader = StrictGradingService(keyword_threshold=90, grammar_penalty=15)
    
    # Test Case 1: Perfect match
    print("\n📝 TEST CASE 1: Perfect Match")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 2: Minor variation (should pass)
    print("\n📝 TEST CASE 2: Minor Variation (Should pass)")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "Mitochondria are the powerhouse of the cell. They produce ATP through cellular respiration."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 3: Missing keywords (Should fail)
    print("\n📝 TEST CASE 3: Missing Keywords (Should fail)")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "Mitochondria are important for energy production in cells."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 4: Spelling mistakes (Should get partial credit)
    print("\n📝 TEST CASE 4: Spelling Mistakes")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "The mitocondria is the powerhous of the cell. It produces ATP thru cellular respiration."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 5: Wrong tense (Should get partial credit)
    print("\n📝 TEST CASE 5: Wrong Tense/Grammar")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "The mitochondria was the powerhouse of the cell. It produced ATP through cellular respiration."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 6: Partial answer (Should fail)
    print("\n📝 TEST CASE 6: Partial Answer")
    teacher = "The mitochondria is the powerhouse of the cell. It produces ATP through cellular respiration."
    student = "Mitochondria produce ATP."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 7: Empty answer
    print("\n📝 TEST CASE 7: Empty Answer")
    teacher = "The mitochondria is the powerhouse of the cell."
    student = ""
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 8: Biology - Cell Theory
    print("\n📝 TEST CASE 8: Biology - Cell Theory")
    teacher = "The cell theory states that all living things are composed of cells, cells are the basic units of life, and all cells come from pre-existing cells."
    student = "Cell theory says that all organisms are made of cells, cells are the basic unit of life, and new cells arise from existing cells."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 9: History - World War II
    print("\n📝 TEST CASE 9: History - World War II")
    teacher = "World War II began in 1939 when Germany invaded Poland. It ended in 1945 with the surrender of Germany and Japan."
    student = "WW2 started in 1939 with Germany's invasion of Poland and finished in 1945 when Germany and Japan surrendered."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 10: Math - Pythagorean Theorem
    print("\n📝 TEST CASE 10: Math - Pythagorean Theorem")
    teacher = "The Pythagorean theorem states that in a right triangle, the square of the hypotenuse equals the sum of squares of the other two sides."
    student = "In a right triangle, a² + b² = c² where c is the hypotenuse."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 11: Extra words allowed (Should pass)
    print("\n📝 TEST CASE 11: Extra Words Allowed (Should pass)")
    teacher = "Water boils at 100 degrees Celsius at sea level."
    student = "At sea level, pure water reaches its boiling point at exactly 100 degrees Celsius. This is a fundamental property of water."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)
    
    # Test Case 12: Good keywords but poor grammar (Partial credit)
    print("\n📝 TEST CASE 12: Good Keywords, Poor Grammar")
    teacher = "Photosynthesis converts sunlight into chemical energy in plants."
    student = "Photosynthesis convert sunlight to chemical energy in plant. It happen in chloroplast."
    result = grader.grade_answer(teacher, student)
    print_result(teacher, student, result)

if __name__ == "__main__":
    main()