from django.test import TestCase
from django.urls import reverse

from apps.attendance.models import AttendanceRecord, AttendanceSession
from apps.accounts.models import User
from apps.auditlog.models import AuditLog
from apps.organizations.models import School, SchoolMembership
from apps.school_structure.models import ClassSubject, SchoolClass, Subject, Teacher
from apps.students.models import Enrollment, Guardian, Student, StudentGuardian

from .models import AcademicYear, Exam, GradeBand, Mark, ReportCardComment, Term


class AcademicWorkflowTests(TestCase):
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
        self.year = AcademicYear.objects.create(
            school=self.school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        self.term = Term.objects.create(
            academic_year=self.year,
            name="Term 1",
            start_date="2026-01-05",
            end_date="2026-04-10",
        )
        self.school_class = SchoolClass.objects.create(school=self.school, name="Grade 4")
        self.subject = Subject.objects.create(school=self.school, name="Mathematics", code="MAT")
        self.teacher_user = User.objects.create_user(
            username="math-teacher",
            email="teacher@example.test",
            password="StrongPass!453",
            role="teacher",
        )
        SchoolMembership.objects.create(user=self.teacher_user, school=self.school, role="teacher")
        self.teacher = Teacher.objects.create(
            school=self.school,
            user=self.teacher_user,
            employee_id="T-001",
            employment_date="2022-01-01",
        )
        ClassSubject.objects.create(
            school_class=self.school_class,
            subject=self.subject,
            teacher=self.teacher,
        )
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
        self.exam = Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=self.subject,
            name="Mid-term",
            scheduled_date="2026-03-10",
            maximum_score=100,
        )
        self.client.force_login(self.admin)

    def test_manager_can_create_year_and_term_within_school_dates(self):
        year_response = self.client.post(
            reverse("academics:year-create", args=[self.school.pk]),
            {
                "name": "2027",
                "start_date": "2027-01-01",
                "end_date": "2027-12-31",
            },
        )
        new_year = AcademicYear.objects.get(school=self.school, name="2027")
        term_response = self.client.post(
            reverse("academics:term-create", args=[self.school.pk]),
            {
                "academic_year": new_year.pk,
                "name": "Term 1",
                "start_date": "2027-01-05",
                "end_date": "2027-04-10",
            },
        )

        self.assertEqual(year_response.status_code, 302)
        self.assertEqual(term_response.status_code, 302)
        self.assertTrue(new_year.terms.filter(name="Term 1").exists())

    def test_term_dates_outside_academic_year_are_rejected(self):
        response = self.client.post(
            reverse("academics:term-create", args=[self.school.pk]),
            {
                "academic_year": self.year.pk,
                "name": "Invalid term",
                "start_date": "2025-12-20",
                "end_date": "2026-01-20",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Term.objects.filter(name="Invalid term").exists())

    def test_manager_can_schedule_exam_for_assigned_class_subject(self):
        response = self.client.post(
            reverse("academics:exam-create", args=[self.school.pk]),
            {
                "term": self.term.pk,
                "school_class": self.school_class.pk,
                "subject": self.subject.pk,
                "name": "End of term",
                "scheduled_date": "2026-04-02",
                "maximum_score": "80",
            },
        )

        exam = Exam.objects.get(name="End of term")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(exam.maximum_score, 80)

    def test_exam_outside_term_dates_is_rejected(self):
        response = self.client.post(
            reverse("academics:exam-create", args=[self.school.pk]),
            {
                "term": self.term.pk,
                "school_class": self.school_class.pk,
                "subject": self.subject.pk,
                "name": "Out of term",
                "scheduled_date": "2026-05-02",
                "maximum_score": "80",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Exam.objects.filter(name="Out of term").exists())

    def test_exam_and_mark_are_recorded_and_mark_can_be_corrected(self):
        mark_response = self.client.post(
            reverse("academics:mark-create", args=[self.school.pk, self.exam.pk]),
            {"student": self.student.pk, "score": "78.50", "remarks": "Good progress"},
        )
        mark = Mark.objects.get(exam=self.exam, student=self.student)
        self.assertEqual(mark_response.status_code, 302)
        self.assertEqual(mark.recorded_by, self.admin)
        self.assertEqual(mark.percentage, 78.5)

        edit_response = self.client.post(
            reverse("academics:mark-edit", args=[self.school.pk, self.exam.pk, mark.pk]),
            {"student": self.student.pk, "score": "82.00", "remarks": "Improved"},
        )
        mark.refresh_from_db()
        self.assertEqual(edit_response.status_code, 302)
        self.assertEqual(str(mark.score), "82.00")
        self.assertEqual(mark.remarks, "Improved")

    def test_mark_above_exam_maximum_is_rejected(self):
        response = self.client.post(
            reverse("academics:mark-create", args=[self.school.pk, self.exam.pk]),
            {"student": self.student.pk, "score": "100.01", "remarks": ""},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Mark.objects.filter(exam=self.exam, student=self.student).exists())

    def test_marks_cannot_be_submitted_until_every_enrolled_student_is_marked(self):
        second_student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Ayo",
            last_name="Njeri",
        )
        Enrollment.objects.create(
            student=second_student,
            school_class=self.school_class,
            start_date="2026-01-05",
        )
        Mark.objects.create(exam=self.exam, student=self.student, score=78, recorded_by=self.admin)
        self.client.force_login(self.teacher_user)

        response = self.client.post(
            reverse("academics:marks-submit", args=[self.school.pk, self.exam.pk])
        )

        self.exam.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "draft")
        self.assertTrue(any("1 missing" in str(message) for message in response.wsgi_request._messages))
        self.assertFalse(
            AuditLog.objects.filter(model_name="Exam", object_id=str(self.exam.pk)).exists()
        )

    def test_teacher_submission_manager_approval_and_revision_locking(self):
        mark = Mark.objects.create(exam=self.exam, student=self.student, score=78, recorded_by=self.admin)
        self.client.force_login(self.teacher_user)
        submit_response = self.client.post(
            reverse("academics:marks-submit", args=[self.school.pk, self.exam.pk])
        )
        self.exam.refresh_from_db()
        self.assertEqual(submit_response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "submitted")
        self.assertEqual(self.exam.marks_submitted_by, self.teacher_user)

        locked_response = self.client.post(
            reverse("academics:mark-edit", args=[self.school.pk, self.exam.pk, mark.pk]),
            {"student": self.student.pk, "score": "82", "remarks": "Updated"},
        )
        self.assertEqual(locked_response.status_code, 403)

        self.client.force_login(self.admin)
        review_url = reverse("academics:marks-review", args=[self.school.pk, self.exam.pk])
        missing_note_response = self.client.post(review_url, {"decision": "revision", "notes": ""})
        self.exam.refresh_from_db()
        self.assertEqual(missing_note_response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "submitted")

        review_response = self.client.post(
            review_url,
            {"decision": "revision", "notes": "Please verify the score entry."},
        )
        self.exam.refresh_from_db()
        self.assertEqual(review_response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "revision")
        self.assertEqual(self.exam.marks_review_notes, "Please verify the score entry.")
        self.assertTrue(
            AuditLog.objects.filter(
                model_name="Exam",
                object_id=str(self.exam.pk),
                details__icontains="submitted to revision",
            ).exists()
        )

        self.client.force_login(self.teacher_user)
        edit_response = self.client.post(
            reverse("academics:mark-edit", args=[self.school.pk, self.exam.pk, mark.pk]),
            {"student": self.student.pk, "score": "82", "remarks": "Corrected"},
        )
        self.exam.refresh_from_db()
        mark.refresh_from_db()
        self.assertEqual(edit_response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "revision")
        self.assertEqual(str(mark.score), "82.00")

        self.client.post(
            reverse("academics:marks-submit", args=[self.school.pk, self.exam.pk])
        )
        self.client.force_login(self.admin)
        approval_response = self.client.post(
            review_url,
            {"decision": "approved", "notes": ""},
        )
        self.exam.refresh_from_db()
        self.assertEqual(approval_response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "approved")
        self.assertEqual(self.exam.marks_reviewed_by, self.admin)

    def test_manager_editing_approved_mark_resets_approval(self):
        self.exam.marks_status = "approved"
        self.exam.save(update_fields=["marks_status"])
        mark = Mark.objects.create(exam=self.exam, student=self.student, score=78, recorded_by=self.admin)

        response = self.client.post(
            reverse("academics:mark-edit", args=[self.school.pk, self.exam.pk, mark.pk]),
            {"student": self.student.pk, "score": "82", "remarks": "Corrected"},
        )

        self.exam.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.exam.marks_status, "draft")
        self.assertIsNone(self.exam.marks_reviewed_by)

    def test_teacher_can_access_assigned_exam_but_not_unassigned_exam(self):
        other_subject = Subject.objects.create(school=self.school, name="English", code="ENG")
        unassigned_exam = Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=other_subject,
            name="English test",
            scheduled_date="2026-03-15",
            maximum_score=50,
        )

        self.client.force_login(self.teacher_user)
        assigned_response = self.client.get(
            reverse("academics:exam-detail", args=[self.school.pk, self.exam.pk])
        )
        unassigned_response = self.client.get(
            reverse("academics:exam-detail", args=[self.school.pk, unassigned_exam.pk])
        )
        create_response = self.client.get(
            reverse("academics:mark-create", args=[self.school.pk, unassigned_exam.pk])
        )
        workspace_response = self.client.get(reverse("academics:workspace", args=[self.school.pk]))

        self.assertEqual(assigned_response.status_code, 200)
        self.assertEqual(unassigned_response.status_code, 403)
        self.assertEqual(create_response.status_code, 403)
        self.assertEqual(list(workspace_response.context["exams"]), [self.exam])

    def test_teacher_cannot_manage_academic_years(self):
        self.client.force_login(self.teacher_user)

        response = self.client.get(reverse("academics:year-create", args=[self.school.pk]))

        self.assertEqual(response.status_code, 403)

    def test_manager_analytics_summarizes_only_approved_marks_and_supports_filters(self):
        self.exam.marks_status = "approved"
        self.exam.save(update_fields=["marks_status"])
        Mark.objects.create(exam=self.exam, student=self.student, score=80, recorded_by=self.admin)
        pending_exam = Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=self.subject,
            name="Unapproved assessment",
            scheduled_date="2026-03-20",
            maximum_score=100,
        )
        Mark.objects.create(exam=pending_exam, student=self.student, score=20, recorded_by=self.admin)

        response = self.client.get(reverse("academics:analytics", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["summary"]["average_percentage"], 80)
        self.assertEqual(response.context["summary"]["student_count"], 1)
        self.assertEqual(response.context["summary"]["exam_count"], 1)
        self.assertEqual(response.context["summary"]["mark_count"], 1)
        self.assertEqual(response.context["trends"].count(), 1)
        self.assertEqual(response.context["student_results"].count(), 1)
        self.assertContains(response, "Academic analytics")
        self.assertNotContains(response, "Unapproved assessment")

        filtered_response = self.client.get(
            reverse("academics:analytics", args=[self.school.pk]),
            {
                "academic_year": self.year.pk,
                "school_class": self.school_class.pk,
                "subject": self.subject.pk,
                "student": self.student.admission_number,
            },
        )
        self.assertEqual(filtered_response.status_code, 200)
        self.assertEqual(filtered_response.context["summary"]["mark_count"], 1)
        self.assertTrue(filtered_response.context["filters_valid"])

    def test_teacher_analytics_excludes_unassigned_classes_and_subjects(self):
        self.exam.marks_status = "approved"
        self.exam.save(update_fields=["marks_status"])
        Mark.objects.create(exam=self.exam, student=self.student, score=80, recorded_by=self.admin)
        unassigned_subject = Subject.objects.create(
            school=self.school,
            name="Science",
            code="SCI",
        )
        ClassSubject.objects.create(school_class=self.school_class, subject=unassigned_subject)
        unassigned_exam = Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=unassigned_subject,
            name="Science exam",
            scheduled_date="2026-03-20",
            maximum_score=100,
            marks_status="approved",
        )
        Mark.objects.create(exam=unassigned_exam, student=self.student, score=10, recorded_by=self.admin)
        self.client.force_login(self.teacher_user)

        response = self.client.get(reverse("academics:analytics", args=[self.school.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["summary"]["average_percentage"], 80)
        self.assertEqual(response.context["summary"]["mark_count"], 1)
        self.assertEqual(response.context["filter_form"].fields["subject"].queryset.count(), 1)
        self.assertNotContains(response, "Science")

    def test_analytics_rejects_filters_outside_teacher_assignments(self):
        unassigned_subject = Subject.objects.create(
            school=self.school,
            name="Science",
            code="SCI",
        )
        ClassSubject.objects.create(school_class=self.school_class, subject=unassigned_subject)
        Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=unassigned_subject,
            name="Science exam",
            scheduled_date="2026-03-20",
            maximum_score=100,
            marks_status="approved",
        )
        self.client.force_login(self.teacher_user)

        response = self.client.get(
            reverse("academics:analytics", args=[self.school.pk]),
            {"subject": unassigned_subject.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["filters_valid"])
        self.assertEqual(response.context["summary"]["mark_count"], 0)
        self.assertContains(response, "Choose valid filters")

    def test_manager_report_card_contains_approved_marks_attendance_and_comment(self):
        self.exam.marks_status = "approved"
        self.exam.save(update_fields=["marks_status"])
        Mark.objects.create(exam=self.exam, student=self.student, score=80, recorded_by=self.admin)
        AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-01",
            created_by=self.admin,
        )
        present_session = AttendanceSession.objects.get(
            school_class=self.school_class,
            date="2026-02-01",
        )
        AttendanceRecord.objects.create(
            session=present_session,
            student=self.student,
            status="present",
            marked_by=self.admin,
        )
        absent_session = AttendanceSession.objects.create(
            school_class=self.school_class,
            date="2026-02-02",
            created_by=self.admin,
        )
        AttendanceRecord.objects.create(
            session=absent_session,
            student=self.student,
            status="absent",
            marked_by=self.admin,
        )
        report_url = reverse(
            "academics:report-card",
            args=[self.school.pk, self.student.pk, self.term.pk],
        )

        response = self.client.post(report_url, {"comment": "A focused and diligent learner."})

        report_comment = ReportCardComment.objects.get(student=self.student, term=self.term)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(report_comment.author, self.admin)
        self.assertTrue(
            AuditLog.objects.filter(
                model_name="ReportCardComment",
                object_id=str(report_comment.pk),
            ).exists()
        )

        report_response = self.client.get(report_url)
        self.assertEqual(report_response.status_code, 200)
        self.assertEqual(report_response.context["average_percentage"], 80)
        self.assertEqual(report_response.context["overall_grade"], None)
        self.assertEqual(report_response.context["attendance_count"], 2)
        self.assertEqual(report_response.context["attendance_percentage"], 50)
        self.assertContains(report_response, "A focused and diligent learner.")
        self.assertContains(report_response, "Print / Save as PDF")

    def test_report_card_hides_unapproved_results_and_is_available_to_linked_guardian(self):
        Mark.objects.create(exam=self.exam, student=self.student, score=80, recorded_by=self.admin)
        parent = User.objects.create_user(
            username="report-parent",
            email="report-parent@example.test",
            password="test-password",
            role="parent",
        )
        guardian = Guardian.objects.create(
            school=self.school,
            user=parent,
            first_name="Maya",
            last_name="Otieno",
            phone="+254700000040",
        )
        StudentGuardian.objects.create(
            student=self.student,
            guardian=guardian,
            relationship="mother",
            can_receive_updates=True,
        )
        self.client.force_login(parent)
        report_url = reverse(
            "academics:report-card",
            args=[self.school.pk, self.student.pk, self.term.pk],
        )

        response = self.client.get(report_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["marks"], [])
        self.assertContains(response, "No approved assessment results")
        self.assertNotContains(response, "80.0%")

    def test_unlinked_guardian_cannot_open_another_student_report_card(self):
        parent = User.objects.create_user(
            username="unlinked-report-parent",
            email="unlinked-report-parent@example.test",
            password="test-password",
            role="parent",
        )
        self.client.force_login(parent)

        response = self.client.get(
            reverse(
                "academics:report-card",
                args=[self.school.pk, self.student.pk, self.term.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_class_teacher_can_view_report_card_and_add_comment(self):
        self.exam.marks_status = "approved"
        self.exam.save(update_fields=["marks_status"])
        Mark.objects.create(exam=self.exam, student=self.student, score=80, recorded_by=self.admin)
        self.school_class.class_teacher = self.teacher
        self.school_class.save(update_fields=["class_teacher"])
        self.client.force_login(self.teacher_user)
        report_url = reverse(
            "academics:report-card",
            args=[self.school.pk, self.student.pk, self.term.pk],
        )

        response = self.client.get(report_url)
        comment_response = self.client.post(report_url, {"comment": "Unauthorized note"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(comment_response.status_code, 302)
        self.assertEqual(
            ReportCardComment.objects.get(student=self.student, term=self.term).author,
            self.teacher_user,
        )

    def test_subject_teacher_cannot_view_whole_report_card(self):
        self.client.force_login(self.teacher_user)
        response = self.client.get(
            reverse(
                "academics:report-card",
                args=[self.school.pk, self.student.pk, self.term.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_academic_year_is_school_scoped(self):
        foreign_year = AcademicYear.objects.create(
            school=self.other_school,
            name="2026",
            start_date="2026-01-01",
            end_date="2026-12-31",
        )
        response = self.client.post(
            reverse("academics:term-create", args=[self.school.pk]),
            {
                "academic_year": foreign_year.pk,
                "name": "Foreign term",
                "start_date": "2026-01-05",
                "end_date": "2026-04-10",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Term.objects.filter(name="Foreign term").exists())

    def test_setting_current_year_unsets_previous_current_year(self):
        self.year.is_current = True
        self.year.save(update_fields=["is_current"])
        next_year = AcademicYear.objects.create(
            school=self.school,
            name="2027",
            start_date="2027-01-01",
            end_date="2027-12-31",
        )

        response = self.client.post(
            reverse("academics:year-current", args=[self.school.pk, next_year.pk])
        )

        self.year.refresh_from_db()
        next_year.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.year.is_current)
        self.assertTrue(next_year.is_current)

    def test_manager_configures_school_grade_bands(self):
        baseline_response = self.client.post(
            reverse("academics:grade-band-create", args=[self.school.pk]),
            {"label": "Needs support", "minimum_percentage": "0"},
        )
        band_response = self.client.post(
            reverse("academics:grade-band-create", args=[self.school.pk]),
            {"label": "A", "minimum_percentage": "80"},
        )

        self.assertEqual(baseline_response.status_code, 302)
        self.assertEqual(band_response.status_code, 302)
        self.assertEqual(GradeBand.objects.filter(school=self.school).count(), 2)

    def test_grade_bands_require_school_specific_zero_baseline(self):
        response = self.client.post(
            reverse("academics:grade-band-create", args=[self.school.pk]),
            {"label": "A", "minimum_percentage": "80"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(GradeBand.objects.filter(school=self.school).exists())

    def test_exam_report_uses_school_grade_bands_and_includes_unmarked_students(self):
        GradeBand.objects.create(school=self.school, label="Needs support", minimum_percentage=0)
        GradeBand.objects.create(school=self.school, label="A", minimum_percentage=80)
        GradeBand.objects.create(school=self.school, label="B", minimum_percentage=60)
        Mark.objects.create(exam=self.exam, student=self.student, score=82, recorded_by=self.admin)
        unmarked_student = Student.objects.create(
            school=self.school,
            admission_number="KJA-1002",
            first_name="Ayo",
            last_name="Njeri",
        )
        Enrollment.objects.create(
            student=unmarked_student,
            school_class=self.school_class,
            start_date="2026-01-05",
        )

        response = self.client.get(reverse("academics:exam-report", args=[self.school.pk, self.exam.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_students"], 2)
        self.assertEqual(response.context["marked_count"], 1)
        self.assertEqual(response.context["average_percentage"], 82)
        self.assertContains(response, "KJA-1002")
        self.assertContains(response, "No mark recorded")
        self.assertEqual(
            {item["band"].label: item["count"] for item in response.context["grade_summary"]},
            {"A": 1, "B": 0, "Needs support": 0},
        )

    def test_teacher_cannot_view_unassigned_exam_report(self):
        self.client.force_login(self.teacher_user)
        response = self.client.get(reverse("academics:exam-report", args=[self.school.pk, self.exam.pk]))

        self.assertEqual(response.status_code, 200)

        other_subject = Subject.objects.create(school=self.school, name="English", code="ENG")
        unassigned_exam = Exam.objects.create(
            term=self.term,
            school_class=self.school_class,
            subject=other_subject,
            name="English test",
            scheduled_date="2026-03-15",
            maximum_score=50,
        )
        response = self.client.get(
            reverse("academics:exam-report", args=[self.school.pk, unassigned_exam.pk])
        )

        self.assertEqual(response.status_code, 403)
