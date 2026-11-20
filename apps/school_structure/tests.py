from io import BytesIO
from tempfile import TemporaryDirectory

from PIL import Image
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import override_settings
from django.urls import reverse

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.students.models import Enrollment, Student

from .models import ClassSubject, SchoolClass, Stream, Subject, Teacher, TimetableSlot


class SchoolStructureTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Kijani Academy", code="KIJANI-001")
        self.other_school = School.objects.create(name="Mwangaza School", code="MWANGAZA-001")
        self.admin = User.objects.create_user(
            username="school-admin",
            email="admin@example.test",
            password="StrongPass!452",
            role="school_admin",
        )
        SchoolMembership.objects.create(user=self.admin, school=self.school, role="school_admin")
        self.client.force_login(self.admin)

    def test_teacher_creation_creates_user_and_school_membership(self):
        response = self.client.post(
            reverse("school_structure:teacher-create", args=[self.school.pk]),
            {
                "employee_id": "t-001",
                "employment_date": "2023-01-02",
                "department": "Science",
                "qualifications": "B.Ed Science",
                "username": "teacher-one",
                "email": "teacher@example.test",
                "first_name": "Asha",
                "last_name": "Mwangi",
                "phone": "+254700000004",
                "password": "StrongPass!453",
            },
        )

        teacher = Teacher.objects.get(school=self.school, employee_id="T-001")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(teacher.user.role, "teacher")
        self.assertTrue(teacher.user.check_password("StrongPass!453"))
        self.assertTrue(
            SchoolMembership.objects.filter(
                user=teacher.user,
                school=self.school,
                role="teacher",
            ).exists()
        )

    def test_teacher_creation_accepts_valid_profile_photo(self):
        image_buffer = BytesIO()
        Image.new("RGB", (1, 1), color="blue").save(image_buffer, format="PNG")
        upload = SimpleUploadedFile(
            "teacher.png",
            image_buffer.getvalue(),
            content_type="image/png",
        )

        with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
            response = self.client.post(
                reverse("school_structure:teacher-create", args=[self.school.pk]),
                {
                    "employee_id": "t-002",
                    "employment_date": "2023-01-02",
                    "department": "Science",
                    "qualifications": "B.Ed Science",
                    "username": "teacher-two",
                    "email": "teacher2@example.test",
                    "first_name": "Asha",
                    "last_name": "Mwangi",
                    "phone": "+254700000005",
                    "password": "StrongPass!453",
                    "profile_photo": upload,
                },
            )
            teacher = Teacher.objects.get(school=self.school, employee_id="T-002")

            self.assertEqual(response.status_code, 302)
            self.assertEqual(teacher.profile_photo.name, "teacher_photos/teacher.png")

    def test_class_stream_subject_and_teacher_assignment_are_connected(self):
        teacher_user = User.objects.create_user(
            username="teacher-one",
            email="teacher@example.test",
            password="StrongPass!453",
            role="teacher",
        )
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="T-001",
            employment_date="2023-01-02",
        )
        school_class = SchoolClass.objects.create(
            school=self.school,
            name="Grade 5",
            capacity=35,
            class_teacher=teacher,
        )
        stream = Stream.objects.create(school_class=school_class, name="A")
        subject = Subject.objects.create(
            school=self.school,
            name="Mathematics",
            code="MAT",
            department="Sciences",
        )
        assignment = ClassSubject.objects.create(
            school_class=school_class,
            subject=subject,
            teacher=teacher,
        )

        self.assertEqual(stream.school_class, school_class)
        self.assertEqual(assignment.teacher, teacher)
        self.assertEqual(assignment.subject.school, school_class.school)

    def test_class_and_subject_creation_pages_persist_records(self):
        class_response = self.client.post(
            reverse("school_structure:class-create", args=[self.school.pk]),
            {"name": "Grade 6", "capacity": 30, "is_active": "on"},
        )
        subject_response = self.client.post(
            reverse("school_structure:subject-create", args=[self.school.pk]),
            {"name": "English", "code": "eng", "department": "Languages", "is_active": "on"},
        )

        self.assertEqual(class_response.status_code, 302)
        self.assertEqual(subject_response.status_code, 302)
        self.assertTrue(SchoolClass.objects.filter(school=self.school, name="Grade 6", capacity=30).exists())
        self.assertTrue(Subject.objects.filter(school=self.school, code="ENG").exists())

    def test_school_managers_cannot_assign_foreign_school_records(self):
        foreign_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        subject = Subject.objects.create(school=self.school, name="English", code="ENG")
        response = self.client.post(
            reverse("school_structure:class-subject-create", args=[self.school.pk]),
            {
                "school_class": foreign_class.pk,
                "subject": subject.pk,
                "teacher": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(ClassSubject.objects.exists())

    def test_non_manager_cannot_create_school_structure(self):
        student = User.objects.create_user(
            username="student-user",
            email="student@example.test",
            password="StrongPass!452",
            role="student",
        )
        SchoolMembership.objects.create(user=student, school=self.school, role="student")
        self.client.force_login(student)

        response = self.client.get(reverse("school_structure:class-create", args=[self.school.pk]))

        self.assertEqual(response.status_code, 403)

    def test_teacher_sees_classes_and_subjects_assigned_to_them(self):
        teacher_user = User.objects.create_user(
            username="assigned-teacher",
            email="assigned@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher_user, school=self.school, role="teacher")
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="T-002",
            employment_date="2023-01-02",
        )
        assigned_class = SchoolClass.objects.create(school=self.school, name="Grade 2")
        other_class = SchoolClass.objects.create(school=self.school, name="Grade 3")
        assigned_subject = Subject.objects.create(school=self.school, name="Science", code="SCI")
        other_subject = Subject.objects.create(school=self.school, name="English", code="ENG")
        ClassSubject.objects.create(
            school_class=assigned_class,
            subject=assigned_subject,
            teacher=teacher,
        )
        ClassSubject.objects.create(
            school_class=other_class,
            subject=other_subject,
            teacher=None,
        )

        self.client.force_login(teacher_user)
        classes_response = self.client.get(reverse("school_structure:classes", args=[self.school.pk]))
        subjects_response = self.client.get(reverse("school_structure:subjects", args=[self.school.pk]))

        self.assertEqual(classes_response.status_code, 200)
        self.assertEqual(list(classes_response.context["classes"]), [assigned_class])
        self.assertEqual(subjects_response.status_code, 200)
        self.assertEqual(list(subjects_response.context["subjects"]), [assigned_subject])

    def test_inactive_teacher_profile_has_no_assigned_subjects(self):
        teacher_user = User.objects.create_user(
            username="inactive-teacher",
            email="inactive@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher_user, school=self.school, role="teacher")
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="T-003",
            employment_date="2023-01-02",
            is_active=False,
        )
        school_class = SchoolClass.objects.create(school=self.school, name="Grade 2")
        subject = Subject.objects.create(school=self.school, name="Science", code="SCI")
        ClassSubject.objects.create(school_class=school_class, subject=subject, teacher=teacher)

        self.client.force_login(teacher_user)
        response = self.client.get(reverse("school_structure:subjects", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["subjects"].exists())

    def test_manager_creates_edits_and_removes_timetable_slot(self):
        teacher_user = User.objects.create_user(
            username="timetable-teacher",
            email="timetable@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="TT-001",
            employment_date="2023-01-02",
        )
        school_class = SchoolClass.objects.create(school=self.school, name="Grade 8")
        subject = Subject.objects.create(school=self.school, name="Geography", code="GEO")
        assignment = ClassSubject.objects.create(
            school_class=school_class,
            subject=subject,
            teacher=teacher,
        )
        create_response = self.client.post(
            reverse("school_structure:timetable-slot-create", args=[self.school.pk]),
            {
                "class_subject": assignment.pk,
                "weekday": 0,
                "starts_at": "08:00",
                "ends_at": "08:40",
                "room": "Room 2",
            },
        )
        slot = TimetableSlot.objects.get(class_subject=assignment)
        edit_response = self.client.post(
            reverse("school_structure:timetable-slot-edit", args=[self.school.pk, slot.pk]),
            {
                "class_subject": assignment.pk,
                "weekday": 0,
                "starts_at": "08:10",
                "ends_at": "08:50",
                "room": "Room 3",
            },
        )
        slot.refresh_from_db()
        delete_response = self.client.post(
            reverse("school_structure:timetable-slot-delete", args=[self.school.pk, slot.pk])
        )

        self.assertEqual(create_response.status_code, 302)
        self.assertEqual(edit_response.status_code, 302)
        self.assertEqual(slot.starts_at.strftime("%H:%M"), "08:10")
        self.assertEqual(slot.room, "Room 3")
        self.assertEqual(delete_response.status_code, 302)
        self.assertFalse(TimetableSlot.objects.filter(pk=slot.pk).exists())

    def test_schedule_rejects_class_and_teacher_time_conflicts(self):
        teacher_user = User.objects.create_user(
            username="conflict-teacher",
            email="conflict@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="TT-002",
            employment_date="2023-01-02",
        )
        school_class = SchoolClass.objects.create(school=self.school, name="Grade 8")
        subject = Subject.objects.create(school=self.school, name="Geography", code="GEO")
        assignment = ClassSubject.objects.create(
            school_class=school_class,
            subject=subject,
            teacher=teacher,
        )
        TimetableSlot.objects.create(
            class_subject=assignment,
            weekday=0,
            starts_at="08:00",
            ends_at="08:40",
        )
        other_subject = Subject.objects.create(school=self.school, name="History", code="HIS")
        other_assignment = ClassSubject.objects.create(
            school_class=school_class,
            subject=other_subject,
            teacher=teacher,
        )

        class_conflict = self.client.post(
            reverse("school_structure:timetable-slot-create", args=[self.school.pk]),
            {
                "class_subject": other_assignment.pk,
                "weekday": 0,
                "starts_at": "08:30",
                "ends_at": "09:10",
                "room": "",
            },
        )
        self.assertEqual(class_conflict.status_code, 200)
        self.assertEqual(TimetableSlot.objects.count(), 1)

        other_class = SchoolClass.objects.create(school=self.school, name="Grade 9")
        other_class_assignment = ClassSubject.objects.create(
            school_class=other_class,
            subject=other_subject,
            teacher=teacher,
        )
        teacher_conflict = self.client.post(
            reverse("school_structure:timetable-slot-create", args=[self.school.pk]),
            {
                "class_subject": other_class_assignment.pk,
                "weekday": 0,
                "starts_at": "08:20",
                "ends_at": "09:00",
                "room": "",
            },
        )
        self.assertEqual(teacher_conflict.status_code, 200)
        self.assertEqual(TimetableSlot.objects.count(), 1)

    def test_adjacent_lessons_are_allowed_and_teacher_sees_only_own_schedule(self):
        teacher_user = User.objects.create_user(
            username="schedule-teacher",
            email="schedule@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher_user, school=self.school, role="teacher")
        teacher = Teacher.objects.create(
            school=self.school,
            user=teacher_user,
            employee_id="TT-003",
            employment_date="2023-01-02",
        )
        school_class = SchoolClass.objects.create(school=self.school, name="Grade 8")
        subject = Subject.objects.create(school=self.school, name="Geography", code="GEO")
        assignment = ClassSubject.objects.create(
            school_class=school_class,
            subject=subject,
            teacher=teacher,
        )
        TimetableSlot.objects.create(
            class_subject=assignment,
            weekday=0,
            starts_at="08:00",
            ends_at="08:40",
        )
        TimetableSlot.objects.create(
            class_subject=assignment,
            weekday=0,
            starts_at="08:40",
            ends_at="09:20",
        )
        other_teacher_user = User.objects.create_user(
            username="other-schedule-teacher",
            email="other-schedule@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        other_teacher = Teacher.objects.create(
            school=self.school,
            user=other_teacher_user,
            employee_id="TT-004",
            employment_date="2023-01-02",
        )
        other_class = SchoolClass.objects.create(school=self.school, name="Grade 9")
        other_subject = Subject.objects.create(school=self.school, name="History", code="HIS")
        other_assignment = ClassSubject.objects.create(
            school_class=other_class,
            subject=other_subject,
            teacher=other_teacher,
        )
        TimetableSlot.objects.create(
            class_subject=other_assignment,
            weekday=0,
            starts_at="08:00",
            ends_at="08:40",
        )

        self.client.force_login(teacher_user)
        response = self.client.get(reverse("school_structure:timetable", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["slots"]), list(TimetableSlot.objects.filter(class_subject=assignment)))

    def test_teacher_cannot_manage_school_timetable(self):
        teacher_user = User.objects.create_user(
            username="read-only-teacher",
            email="readonly@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        SchoolMembership.objects.create(user=teacher_user, school=self.school, role="teacher")
        self.client.force_login(teacher_user)

        response = self.client.get(reverse("school_structure:timetable-slot-create", args=[self.school.pk]))

        self.assertEqual(response.status_code, 403)

    def test_schedule_rejects_room_conflict_and_invalid_time_range(self):
        first_teacher_user = User.objects.create_user(
            username="room-teacher-one",
            email="room-one@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        second_teacher_user = User.objects.create_user(
            username="room-teacher-two",
            email="room-two@example.test",
            password="StrongPass!452",
            role="teacher",
        )
        first_teacher = Teacher.objects.create(
            school=self.school,
            user=first_teacher_user,
            employee_id="ROOM-001",
            employment_date="2023-01-02",
        )
        second_teacher = Teacher.objects.create(
            school=self.school,
            user=second_teacher_user,
            employee_id="ROOM-002",
            employment_date="2023-01-02",
        )
        first_class = SchoolClass.objects.create(school=self.school, name="Grade 8")
        second_class = SchoolClass.objects.create(school=self.school, name="Grade 9")
        subject = Subject.objects.create(school=self.school, name="Geography", code="GEO")
        first_assignment = ClassSubject.objects.create(
            school_class=first_class,
            subject=subject,
            teacher=first_teacher,
        )
        second_assignment = ClassSubject.objects.create(
            school_class=second_class,
            subject=subject,
            teacher=second_teacher,
        )
        TimetableSlot.objects.create(
            class_subject=first_assignment,
            weekday=1,
            starts_at="10:00",
            ends_at="10:40",
            room="Lab 1",
        )

        room_conflict = self.client.post(
            reverse("school_structure:timetable-slot-create", args=[self.school.pk]),
            {
                "class_subject": second_assignment.pk,
                "weekday": 1,
                "starts_at": "10:20",
                "ends_at": "11:00",
                "room": "lab 1",
            },
        )
        invalid_time = self.client.post(
            reverse("school_structure:timetable-slot-create", args=[self.school.pk]),
            {
                "class_subject": second_assignment.pk,
                "weekday": 1,
                "starts_at": "11:00",
                "ends_at": "10:00",
                "room": "Lab 2",
            },
        )

        self.assertEqual(room_conflict.status_code, 200)
        self.assertEqual(invalid_time.status_code, 200)
        self.assertEqual(TimetableSlot.objects.count(), 1)
