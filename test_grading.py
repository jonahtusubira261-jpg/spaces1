from exams.services.grading_service import grading_service

def test():
    cases = [
        {
            "id": 1,
            "name": "Minor Variation",
            "t": "The mitochondria is the powerhouse of the cell.",
            "s": "The mitochondria is the powerhouse of the cell."
        },
        {
            "id": 2,
            "name": "Minor Variation",
            "t": "The mitochondria is the powerhouse of the cell.",
            "s": "Mitochondria are the powerhouse of the cell."
        },        
        {
            "id": 11,
            "name": "Extra Words (Case 11)",
            "t": "Water boils at 100 degrees Celsius at sea level.",
            "s": "At sea level, pure water reaches its boiling point at exactly 100 degrees Celsius. This is a fundamental property of water."
        },
        {
            "id": 12,
            "name": "Poor Grammar (Case 12)",
            "t": "Photosynthesis converts sunlight into chemical energy.",
            "s": "photosynthesis convert sunlight to chemical energy."
        }
    ]

    for c in cases:
        res = grading_service.grade_answer(c['t'], c['s'])
        print(f"--- TEST {c['id']}: {c['name']} ---")
        print(f"Student: {c['s']}")
        print(f"Correct: {res['is_correct']} | Score: {res['score']}")
        print(f"Feedback: {res['feedback']}\n")

if __name__ == "__main__":
    test()