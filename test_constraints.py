from constraints import is_subject_qualified, check_teacher_placement, get_teacher_remaining_weekly_capacity, gl_match

class MockTeacher:
    def __init__(self, subjects, max_hours_per_day, stay_window_hours):
        self.subjects = subjects
        self.max_hours_per_day = max_hours_per_day
        self.stay_window_hours = stay_window_hours

def run_tests():
    print("Testing Qualification Matching...")
    t1 = MockTeacher("Math, English", 8, 10)
    assert is_subject_qualified(t1, "Math") == True
    assert is_subject_qualified(t1, "Science") == False
    assert is_subject_qualified(t1, "English") == True
    print("Qualification OK.")

    print("Testing Daily Load Limits...")
    t2 = MockTeacher("", 6, 8)
    t_busy_day = set(range(480, 780, 5)) # 5 hours used (8am - 1pm)
    assert check_teacher_placement(t2, t_busy_day, 780, 60) == True # Add 1 hr -> 6 hours (OK)
    assert check_teacher_placement(t2, t_busy_day, 780, 65) == False # Add 65 min -> >6 hrs (FAIL)
    print("Daily Load OK.")

    print("Testing Stay Window Hours...")
    t3 = MockTeacher("", 8, 9)
    # Teacher is there from 08:00 (480) to 12:00 (720) = 4 hours
    t_busy_day2 = set(range(480, 720, 5))
    # Add a class at 16:00 (960) for 1 hr (60m). Span = 480 to 1020 = 540 mins (9 hours). OK (since stay_window = 9 hr)
    assert check_teacher_placement(t3, t_busy_day2, 960, 60) == True
    # Add a class at 16:05 (965) for 1 hr (60m). Span = 480 to 1025 = 545 mins (> 9 hours). FAIL
    assert check_teacher_placement(t3, t_busy_day2, 965, 60) == False
    print("Stay Window OK.")

    print("Testing Weekly Capacity...")
    t4 = MockTeacher("", 6, 8) # 6 hours per day max
    t_busy = {
        'Monday': set(range(480, 780, 5)), # 5 hrs
        'Tuesday': set(), # 0 hrs
        'Wednesday': set(range(480, 840, 5)) # 6 hrs
    }
    # Remaining capacity = (6-5) + (6-0) + (6-6) = 1 + 6 + 0 = 7 hours = 420 mins
    cap = get_teacher_remaining_weekly_capacity(t4, t_busy)
    assert cap == 420, f"Expected 420, got {cap}"
    print("Weekly Capacity OK.")

    print("Testing Grade Level Matching...")
    assert gl_match("11", "Grade 11, Grade 12") == True
    assert gl_match("10", "All SHS") == False
    assert gl_match("11", "All SHS") == True
    print("Grade Level OK.")

    print("All unit tests passed.")

if __name__ == '__main__':
    run_tests()
