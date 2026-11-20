from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.school_structure.models import ClassSubject, SchoolClass, Subject, Teacher
from apps.students.models import Enrollment, Student

from .models import (
    Assignment,
    AssignmentSubmission,
    Course,
    Lesson,
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamQuestion,
)


class LearningWorkflowTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kiboko Academy", code="KIBOKO-001")
        self.other_school = School.objects.create(name="Mwema Secondary", code="MWEMA-001")

        self.manager = User.objects.create_user(
            username="school-manager",
            email="manager@example.test",
            password="secret123",
            first_name="Njeri",
            last_name="Wangari",
            role="school_admin",
        )
        SchoolMembership.objects.create(user=self.manager, school=self.school, role="school_admin")

        self.teacher_user = User.objects.create_user(
            username="teacher-one",
            email="teacher@example.test",
            password="secret123",
            first_name="James",
            last_name="Kibet",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.teacher_user, school=self.school, role="teacher")
        self.teacher = Teacher.objects.create(
            school=self.school,
            user=self.teacher_user,
            employee_id="EMP-001",
            employment_date="2024-01-02",
        )

        self.school_class = SchoolClass.objects.create(school=self.school, name="Form 2A")
        self.subject = Subject.objects.create(school=self.school, name="Biology", code="BIO")
        self.class_subject = ClassSubject.objects.create(
            school_class=self.school_class,
            subject=self.subject,
            teacher=self.teacher,
        )
        self.course = Course.objects.create(
            class_subject=self.class_subject,
            title="Cell Biology",
            description="Understanding how cells divide and transport nutrients.",
            is_published=True,
        )
        Lesson.objects.create(
            course=self.course,
            title="Cell Structure",
            content="Cell membranes and organelles.",
            position=1,
            is_published=True,
        )
        Assignment.objects.create(
            course=self.course,
            title="Microscope checklist",
            instructions="Prepare a summary of five organelles.",
            maximum_score=40,
            is_published=True,
        )
        OnlineExam.objects.create(
            course=self.course,
            title="Cells Quiz",
            instructions="Answer all questions.",
            is_published=True,
        )

        self.other_teacher_user = User.objects.create_user(
            username="teacher-two",
            email="teacher2@example.test",
            password="secret123",
            first_name="Faith",
            last_name="Omondi",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.other_teacher_user, school=self.school, role="teacher")
        self.other_teacher = Teacher.objects.create(
            school=self.school,
            user=self.other_teacher_user,
            employee_id="EMP-002",
            employment_date="2024-01-03",
        )

        self.other_class = SchoolClass.objects.create(school=self.school, name="Form 3B")
        self.other_subject = Subject.objects.create(school=self.school, name="Physics", code="PHY")
        self.other_class_subject = ClassSubject.objects.create(
            school_class=self.other_class,
            subject=self.other_subject,
            teacher=self.other_teacher,
        )
        self.other_course = Course.objects.create(
            class_subject=self.other_class_subject,
            title="Electricity and Magnetism",
            description="A different course for the other teacher.",
            is_published=True,
        )

        self.student = User.objects.create_user(
            username="student-one",
            email="student@example.test",
            password="secret123",
            first_name="Amani",
            last_name="Mutua",
            role="student",
        )
        SchoolMembership.objects.create(user=self.student, school=self.school, role="student")
        self.student_record = Student.objects.create(
            school=self.school,
            user=self.student,
            admission_number="KIB-1001",
            first_name="Amani",
            last_name="Mutua",
        )
        Enrollment.objects.create(
            student=self.student_record,
            school_class=self.school_class,
        )

    def test_manager_can_open_learning_workspace(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("learning:workspace", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course.title)
        self.assertContains(response, self.other_course.title)

    def test_teacher_only_sees_assigned_courses(self):
        self.client.force_login(self.teacher_user)
        response = self.client.get(reverse("learning:workspace", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course.title)
        self.assertNotContains(response, self.other_course.title)

    def test_student_can_view_published_course_details(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("learning:course-detail", args=[self.school.pk, self.course.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course.title)
        self.assertContains(response, "Microscope checklist")
        self.assertContains(response, "Cells Quiz")

    def test_student_can_read_published_lesson_for_enrolled_course(self):
        lesson = self.course.lessons.get()
        self.client.force_login(self.student)

        response = self.client.get(
            reverse("learning:lesson-detail", args=[self.school.pk, lesson.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cell membranes and organelles.")

    def test_student_workspace_only_lists_courses_for_current_enrollment(self):
        self.client.force_login(self.student)
        response = self.client.get(reverse("learning:workspace", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.course.title)
        self.assertNotContains(response, self.other_course.title)

    def test_student_can_submit_assignment_and_update_it_before_due_date(self):
        self.client.force_login(self.student)
        url = reverse("learning:assignment-detail", args=[self.school.pk, self.course.assignments.get().pk])

        response = self.client.post(url, {"answer_text": "My written work."})

        self.assertRedirects(response, url)
        submission = AssignmentSubmission.objects.get(
            assignment=self.course.assignments.get(),
            student=self.student_record,
        )
        self.assertEqual(submission.answer_text, "My written work.")

        response = self.client.post(url, {"answer_text": "Updated written work."})

        self.assertRedirects(response, url)
        submission.refresh_from_db()
        self.assertEqual(submission.answer_text, "Updated written work.")

    def test_student_cannot_access_assignment_for_another_class(self):
        self.client.force_login(self.student)
        other_assignment = Assignment.objects.create(
            course=self.other_course,
            title="Other class work",
            instructions="Not for this student.",
            is_published=True,
        )

        response = self.client.get(
            reverse("learning:assignment-detail", args=[self.school.pk, other_assignment.pk])
        )

        self.assertEqual(response.status_code, 403)

    def test_assigned_teacher_can_grade_submission_with_score_cap(self):
        assignment = self.course.assignments.get()
        submission = AssignmentSubmission.objects.create(
            assignment=assignment,
            student=self.student_record,
            answer_text="My work.",
        )
        self.client.force_login(self.teacher_user)
        url = reverse(
            "learning:submission-grade",
            args=[self.school.pk, assignment.pk, submission.pk],
        )

        response = self.client.post(url, {"score": "41", "feedback": "Too high"})

        self.assertRedirects(
            response,
            reverse("learning:assignment-detail", args=[self.school.pk, assignment.pk]),
        )
        submission.refresh_from_db()
        self.assertIsNone(submission.score)

        response = self.client.post(url, {"score": "38.5", "feedback": "Good work."})

        self.assertRedirects(
            response,
            reverse("learning:assignment-detail", args=[self.school.pk, assignment.pk]),
        )
        submission.refresh_from_db()
        self.assertEqual(str(submission.score), "38.50")
        self.assertEqual(submission.feedback, "Good work.")
        self.assertEqual(submission.graded_by, self.teacher_user)
        self.assertIsNotNone(submission.graded_at)

    def test_student_cannot_grade_assignment_submission(self):
        assignment = self.course.assignments.get()
        submission = AssignmentSubmission.objects.create(
            assignment=assignment,
            student=self.student_record,
            answer_text="My work.",
        )
        self.client.force_login(self.student)

        response = self.client.post(
            reverse(
                "learning:submission-grade",
                args=[self.school.pk, assignment.pk, submission.pk],
            ),
            {"score": "20", "feedback": "Changed"},
        )

        self.assertEqual(response.status_code, 403)
        submission.refresh_from_db()
        self.assertIsNone(submission.score)

    def test_student_can_submit_exam_and_receives_server_scored_result_once(self):
        exam = self.course.online_exams.get()
        question = OnlineExamQuestion.objects.create(
            exam=exam,
            prompt="Which organelle stores genetic material?",
            choice_a="Nucleus",
            choice_b="Cell wall",
            choice_c="Ribosome",
            choice_d="Vacuole",
            correct_choice="a",
            points="2.50",
            position=1,
        )
        self.client.force_login(self.student)
        url = reverse("learning:online-exam-attempt", args=[self.school.pk, exam.pk])

        response = self.client.post(url, {f"question_{question.pk}": "a"})

        self.assertRedirects(response, url)
        attempt = OnlineExamAttempt.objects.get(exam=exam, student=self.student_record)
        self.assertEqual(str(attempt.score), "2.50")
        self.assertEqual(attempt.answers, {str(question.pk): "a"})

        self.client.post(url, {f"question_{question.pk}": "b"})
        attempt.refresh_from_db()
        self.assertEqual(str(attempt.score), "2.50")
        self.assertEqual(attempt.answers, {str(question.pk): "a"})

    def test_student_cannot_take_exam_before_open_time(self):
        exam = self.course.online_exams.get()
        exam.opens_at = timezone.now() + timedelta(days=1)
        exam.save(update_fields=("opens_at",))
        question = OnlineExamQuestion.objects.create(
            exam=exam,
            prompt="A question?",
            choice_a="A",
            choice_b="B",
            choice_c="C",
            choice_d="D",
            correct_choice="a",
            position=1,
        )
        self.client.force_login(self.student)

        response = self.client.post(
            reverse("learning:online-exam-attempt", args=[self.school.pk, exam.pk]),
            {f"question_{question.pk}": "a"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(OnlineExamAttempt.objects.filter(exam=exam).exists())
        self.assertContains(response, "opens")

    def test_assigned_teacher_can_review_exam_results(self):
        exam = self.course.online_exams.get()
        OnlineExamAttempt.objects.create(
            exam=exam,
            student=self.student_record,
            submitted_at=timezone.now(),
            answers={},
            score="0.00",
        )
        self.client.force_login(self.teacher_user)

        response = self.client.get(
            reverse("learning:online-exam-attempt", args=[self.school.pk, exam.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Amani Mutua")
        self.assertContains(response, "0.00")

    def test_manager_can_create_course_for_school_class_subject(self):
        chemistry = Subject.objects.create(school=self.school, name="Chemistry", code="CHEM")
        class_subject = ClassSubject.objects.create(
            school_class=self.school_class,
            subject=chemistry,
            teacher=self.teacher,
        )
        self.client.force_login(self.manager)

        response = self.client.post(
            reverse("learning:course-create", args=[self.school.pk]),
            {
                "class_subject": class_subject.pk,
                "title": "Introduction to Chemistry",
                "description": "Atoms and reactions.",
                "is_published": "on",
            },
        )

        course = Course.objects.get(class_subject=class_subject)
        self.assertRedirects(
            response,
            reverse("learning:course-detail", args=[self.school.pk, course.pk]),
        )
        self.assertTrue(course.is_published)

    def test_teacher_cannot_create_course_for_another_teachers_subject(self):
        chemistry = Subject.objects.create(school=self.school, name="Chemistry", code="CHEM")
        class_subject = ClassSubject.objects.create(
            school_class=self.other_class,
            subject=chemistry,
            teacher=self.other_teacher,
        )
        self.client.force_login(self.teacher_user)

        response = self.client.post(
            reverse("learning:course-create", args=[self.school.pk]),
            {
                "class_subject": class_subject.pk,
                "title": "Unauthorized course",
                "description": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Course.objects.filter(class_subject=class_subject).exists())
        self.assertContains(response, "Select a valid choice")

    def test_teacher_can_create_and_publish_lesson_and_assignment(self):
        self.client.force_login(self.teacher_user)

        lesson_response = self.client.post(
            reverse("learning:lesson-create", args=[self.school.pk, self.course.pk]),
            {
                "title": "Cell Division",
                "content": "Notes on mitosis.",
                "position": 2,
                "is_published": "on",
            },
        )
        self.assertRedirects(
            lesson_response,
            reverse("learning:course-detail", args=[self.school.pk, self.course.pk]),
        )
        self.assertTrue(self.course.lessons.filter(title="Cell Division", is_published=True).exists())

        assignment_response = self.client.post(
            reverse("learning:assignment-create", args=[self.school.pk, self.course.pk]),
            {
                "title": "Mitosis worksheet",
                "instructions": "Explain each phase.",
                "maximum_score": "25",
                "is_published": "on",
            },
        )
        self.assertRedirects(
            assignment_response,
            reverse("learning:course-detail", args=[self.school.pk, self.course.pk]),
        )
        self.assertTrue(self.course.assignments.filter(title="Mitosis worksheet", is_published=True).exists())

    def test_teacher_can_create_exam_question_then_publish_exam(self):
        self.client.force_login(self.teacher_user)
        create_url = reverse("learning:exam-create", args=[self.school.pk, self.course.pk])

        response = self.client.post(
            create_url,
            {
                "action": "save_exam",
                "title": "Cell Review",
                "instructions": "Choose the best answer.",
            },
        )

        exam = OnlineExam.objects.get(course=self.course, title="Cell Review")
        manage_url = reverse(
            "learning:exam-manage",
            args=[self.school.pk, self.course.pk, exam.pk],
        )
        self.assertRedirects(response, manage_url)

        question_response = self.client.post(
            manage_url,
            {
                "action": "add_question",
                "prompt": "Where is DNA stored?",
                "choice_a": "Nucleus",
                "choice_b": "Cell wall",
                "choice_c": "Ribosome",
                "choice_d": "Vacuole",
                "correct_choice": "a",
                "points": "2",
                "position": "1",
            },
        )
        self.assertRedirects(question_response, manage_url)
        self.assertEqual(exam.questions.count(), 1)

        publish_response = self.client.post(
            manage_url,
            {
                "action": "save_exam",
                "title": "Cell Review",
                "instructions": "Choose the best answer.",
                "is_published": "on",
            },
        )
        self.assertRedirects(publish_response, manage_url)
        exam.refresh_from_db()
        self.assertTrue(exam.is_published)

    def test_exam_questions_cannot_change_after_student_attempt(self):
        exam = self.course.online_exams.get()
        OnlineExamQuestion.objects.create(
            exam=exam,
            prompt="A question?",
            choice_a="A",
            choice_b="B",
            choice_c="C",
            choice_d="D",
            correct_choice="a",
            position=1,
        )
        OnlineExamAttempt.objects.create(
            exam=exam,
            student=self.student_record,
            submitted_at=timezone.now(),
            answers={},
            score="0.00",
        )
        self.client.force_login(self.teacher_user)
        url = reverse("learning:exam-manage", args=[self.school.pk, self.course.pk, exam.pk])

        response = self.client.post(
            url,
            {
                "action": "add_question",
                "prompt": "A later question?",
                "choice_a": "A",
                "choice_b": "B",
                "choice_c": "C",
                "choice_d": "D",
                "correct_choice": "a",
                "points": "1",
                "position": "2",
            },
        )

        self.assertRedirects(response, url)
        self.assertEqual(exam.questions.count(), 1)
