import csv
import io
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.organizations.models import School, SchoolMembership
from apps.school_structure.models import SchoolClass, Teacher
from apps.students.models import Enrollment, Student

from .models import AttendanceRecord, AttendanceSession


class AttendanceWorkflowTests(TestCase):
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
        self.school_class = SchoolClass.objects.create(school=self.school, name="Grade 4")
        self.student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1001",
            first_name="Nia",
            last_name="Otieno",
        )
        Enrollment.objects.create(
            student=self.student,
            school_class=self.school_class,
            start_date="2026-01-05",
        )
        self.teacher_user = User.objects.create_user(
            username="class-teacher",
            email="teacher@example.test",
            password="StrongPass!453",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.teacher_user, school=self.school, role="teacher")
        self.teacher = Teacher.objects.create(
            school=self.school,
            user=self.teacher_user,
            employee_id="T-001",
            employment_date="2020-01-01",
        )
        self.school_class.class_teacher = self.teacher
        self.school_class.save()
        self.url = reverse("attendance:class-register", args=[self.school.pk, self.school_class.pk])
        self.client.force_login(self.admin)

    def test_manager_can_create_and_update_daily_attendance(self):
        response = self.client.post(
            self.url,
            {
                "date": "2026-02-02",
                f"status_{self.student.pk}": "present",
                f"remarks_{self.student.pk}": "On time",
            },
        )

        session = AttendanceSession.objects.get(school_class=self.school_class, date="2026-02-02")
        record = AttendanceRecord.objects.get(session=session, student=self.student)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(record.status, "present")
        self.assertEqual(record.marked_by, self.admin)

        response = self.client.post(
            f"{self.url}?date=2026-02-02",
            {
                "date": "2026-02-02",
                f"status_{self.student.pk}": "late",
                f"remarks_{self.student.pk}": "Arrived after assembly",
            },
        )
        record.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(AttendanceSession.objects.filter(school_class=self.school_class).count(), 1)
        self.assertEqual(record.status, "late")
        self.assertEqual(record.remarks, "Arrived after assembly")

    def test_register_includes_only_students_enrolled_on_selected_date(self):
        not_yet_enrolled = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Ayo",
            last_name="Njeri",
        )
        Enrollment.objects.create(
            student=not_yet_enrolled,
            school_class=self.school_class,
            start_date="2026-03-01",
        )

        response = self.client.get(self.url, {"date": "2026-02-02"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["students"], [self.student])
        self.assertNotContains(response, "KJA-1002")

    def test_teacher_can_take_attendance_for_assigned_class(self):
        self.client.force_login(self.teacher_user)

        response = self.client.post(
            self.url,
            {
                "date": "2026-02-02",
                f"status_{self.student.pk}": "absent",
                f"remarks_{self.student.pk}": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            AttendanceRecord.objects.filter(
                session__school_class=self.school_class,
                student=self.student,
                status="absent",
            ).exists()
        )

    def test_teacher_cannot_take_attendance_for_unassigned_class(self):
        unassigned_class = SchoolClass.objects.create(school=self.school, name="Grade 5")
        self.client.force_login(self.teacher_user)

        response = self.client.get(
            reverse("attendance:class-register", args=[self.school.pk, unassigned_class.pk])
        )

        self.assertEqual(response.status_code, 403)

    def test_non_members_cannot_access_class_attendance(self):
        outsider = User.objects.create_user(
            username="outsider",
            email="outsider@example.test",
            password="StrongPass!454",
            role="teacher",
        )
        self.client.force_login(outsider)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_invalid_attendance_status_does_not_save_session(self):
        response = self.client.post(
            self.url,
            {
                "date": "2026-02-02",
                f"status_{self.student.pk}": "unknown",
                f"remarks_{self.student.pk}": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(AttendanceSession.objects.exists())

    def test_attendance_record_rejects_student_from_another_school(self):
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        session = AttendanceSession(school_class=self.school_class, date="2026-02-02")
        session.save()
        record = AttendanceRecord(session=session, student=other_student, status="present")

        with self.assertRaises(ValidationError):
            record.full_clean()

    def test_manager_attendance_report_is_date_filtered_and_school_scoped(self):
        session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=session,
            student=self.student,
            status="present",
            marked_by=self.admin,
        )
        absent_student = None
        for index, status in enumerate(("late", "absent", "excused"), start=2):
            student = Student.objects.create(
                school=self.school,
                admission_number=f"KJA-100{index}",
                first_name=f"Student{index}",
                last_name="Otieno",
            )
            Enrollment.objects.create(
                student=student,
                school_class=self.school_class,
                start_date="2026-01-05",
            )
            AttendanceRecord.objects.create(
                session=session,
                student=student,
                status=status,
                marked_by=self.admin,
            )
            if status == "absent":
                absent_student = student

        follow_up_session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-03",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=follow_up_session,
            student=absent_student,
            status="absent",
            marked_by=self.admin,
        )

        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        Enrollment.objects.create(student=other_student, school_class=other_class, start_date="2026-01-05")
        other_session = AttendanceSession.objects.create(
            school_class=other_class,
            date="2026-02-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=other_session,
            student=other_student,
            status="absent",
            marked_by=self.admin,
        )

        response = self.client.get(
            reverse("attendance:report", args=[self.school.pk]),
            {"start_date": "2026-02-01", "end_date": "2026-02-03"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["totals"], {
            "sessions": 2,
            "present": 1,
            "late": 1,
            "absent": 2,
            "excused": 1,
        })
        self.assertEqual(len(response.context["class_summaries"]), 1)
        self.assertEqual(response.context["class_summaries"][0]["attendance_rate"], 50.0)
        student_summaries = response.context["student_summaries"]
        self.assertEqual(student_summaries[0]["student_id"], absent_student.pk)
        self.assertEqual(student_summaries[0]["absent"], 2)
        self.assertEqual(student_summaries[0]["attendance_rate"], 0.0)
        self.assertContains(response, "Attendance rate")
        self.assertContains(response, "Student attendance follow-up")
        self.assertContains(response, absent_student.full_name)
        self.assertNotContains(response, "Mwangaza")

    def test_attendance_report_rejects_reversed_date_range(self):
        response = self.client.get(
            reverse("attendance:report", args=[self.school.pk]),
            {"start_date": "2026-02-03", "end_date": "2026-02-01"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["report_ready"])
        self.assertContains(response, "The end date must be on or after the start date.")

    def test_teacher_cannot_view_school_attendance_report(self):
        self.client.force_login(self.teacher_user)

        response = self.client.get(reverse("attendance:report", args=[self.school.pk]))
        export_response = self.client.get(reverse("attendance:export", args=[self.school.pk]))

        self.assertEqual(response.status_code, 403)
        self.assertEqual(export_response.status_code, 403)

    def test_manager_can_export_date_filtered_school_attendance_csv(self):
        self.student.first_name = "=HYPERLINK(\"https://example.test\")"
        self.student.save(update_fields=["first_name"])
        session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=session,
            student=self.student,
            status="late",
            marked_by=self.admin,
        )
        outside_range = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-10",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=outside_range,
            student=self.student,
            status="present",
            marked_by=self.admin,
        )
        other_class = SchoolClass.objects.create(school=self.other_school, name="Grade 1")
        other_student = Student.objects.create(
            school=self.other_school,
            admission_number="MWS-001",
            first_name="Maya",
            last_name="Kamau",
        )
        Enrollment.objects.create(student=other_student, school_class=other_class, start_date="2026-01-05")
        other_session = AttendanceSession.objects.create(
            school_class=other_class,
            date="2026-02-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=other_session,
            student=other_student,
            status="absent",
            marked_by=self.admin,
        )

        response = self.client.get(
            reverse("attendance:export", args=[self.school.pk]),
            {"start_date": "2026-02-01", "end_date": "2026-02-03"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8"))))
        self.assertEqual(rows[0], ["Date", "Class", "Student", "Admission number", "Status"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1:], ["Grade 4", "'=HYPERLINK(\"https://example.test\") Otieno", "KJA-1001", "Late"])

        invalid_response = self.client.get(
            reverse("attendance:export", args=[self.school.pk]),
            {"start_date": "2026-02-03", "end_date": "2026-02-01"},
        )
        self.assertEqual(invalid_response.status_code, 200)
        self.assertContains(invalid_response, "The end date must be on or after the start date.")
