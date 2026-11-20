from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.auditlog.services import record_audit_event
from apps.organizations.access import can_manage_school, get_school_access
from apps.school_structure.models import Teacher
from apps.students.models import Enrollment, Student

from .forms import (
    AssignmentForm,
    AssignmentSubmissionForm,
    CourseForm,
    GradeSubmissionForm,
    LessonForm,
    OnlineExamForm,
    OnlineExamAttemptForm,
    OnlineExamQuestionForm,
)
from .models import (
    Assignment,
    AssignmentSubmission,
    Course,
    Lesson,
    OnlineExam,
    OnlineExamAttempt,
    OnlineExamQuestion,
)


def _teacher_for_school(user, school):
    if user.role != "teacher":
        return None
    return Teacher.objects.filter(school=school, user=user, is_active=True).first()


def _can_teach_course(teacher, course):
    return bool(
        teacher
        and (
            course.class_subject.teacher_id == teacher.pk
            or course.class_subject.school_class.class_teacher_id == teacher.pk
        )
    )


def _can_manage_course_content(user, membership, teacher, course):
    return can_manage_school(user, membership) or _can_teach_course(teacher, course)


def _save_validated_model(form, instance, **relationships):
    obj = form.save(commit=False)
    for field, value in relationships.items():
        setattr(obj, field, value)
    try:
        obj.full_clean()
    except ValidationError as error:
        if hasattr(error, "message_dict"):
            for field, errors in error.message_dict.items():
                for message in errors:
                    form.add_error(field if field in form.fields else None, message)
        else:
            form.add_error(None, error)
        return None
    obj.save()
    return obj


def _student_for_course(user, membership, school, course):
    if not membership or membership.role != "student" or user.role != "student":
        return None
    today = timezone.localdate()
    return Student.objects.filter(
        user=user,
        school=school,
        enrollments__school_class=course.class_subject.school_class,
        enrollments__status="active",
        enrollments__start_date__lte=today,
    ).filter(
        Q(enrollments__end_date__gte=today) | Q(enrollments__end_date__isnull=True),
    ).distinct().first()


@login_required
def learning_workspace_view(request, school_id):
    school, membership = get_school_access(request.user, school_id)
    can_manage = can_manage_school(request.user, membership)
    teacher = _teacher_for_school(request.user, school)

    if not can_manage and membership is None:
        return HttpResponseForbidden("You do not have access to this school learning workspace.")

    courses = Course.objects.filter(class_subject__school_class__school=school).select_related(
        "class_subject__school_class",
        "class_subject__subject",
        "class_subject__teacher__user",
    ).prefetch_related("lessons", "assignments", "online_exams")

    if not can_manage:
        if teacher:
            courses = courses.filter(
                Q(class_subject__teacher=teacher) | Q(class_subject__school_class__class_teacher=teacher)
            )
        elif membership and membership.role == "student" and request.user.role == "student":
            today = timezone.localdate()
            courses = courses.filter(
                is_published=True,
                class_subject__school_class__enrollments__student__user=request.user,
                class_subject__school_class__enrollments__status="active",
                class_subject__school_class__enrollments__start_date__lte=today,
            ).filter(
                Q(class_subject__school_class__enrollments__end_date__gte=today)
                | Q(class_subject__school_class__enrollments__end_date__isnull=True),
            ).distinct()
        else:
            courses = courses.none()
    else:
        courses = courses.order_by("class_subject__school_class__name", "class_subject__subject__name", "title")

    if not can_manage and membership and membership.role not in {"teacher", "student"}:
        return HttpResponseForbidden("You do not have permission to view this learning workspace.")

    courses = list(courses.order_by("class_subject__school_class__name", "class_subject__subject__name", "title"))
    context = {
        "school": school,
        "membership": membership,
        "can_manage": can_manage,
        "teacher": teacher,
        "courses": courses,
        "can_create_courses": can_manage or bool(teacher),
    }
    return render(request, "learning/workspace.html", context)


@login_required
def course_detail_view(request, school_id, course_id):
    school, membership = get_school_access(request.user, school_id)
    can_manage = can_manage_school(request.user, membership)
    teacher = _teacher_for_school(request.user, school)

    course = get_object_or_404(
        Course.objects.select_related(
            "class_subject__school_class",
            "class_subject__subject",
            "class_subject__teacher__user",
        ).prefetch_related("lessons", "assignments", "online_exams"),
        pk=course_id,
        class_subject__school_class__school=school,
    )

    allowed = can_manage
    if not allowed:
        allowed = _can_teach_course(teacher, course)
    student = _student_for_course(request.user, membership, school, course)
    if not allowed and student:
        allowed = course.is_published
    if not allowed:
        return HttpResponseForbidden("You do not have permission to view this course.")
    can_edit = _can_manage_course_content(request.user, membership, teacher, course)

    lessons = course.lessons.all().order_by("position", "pk")
    assignments = course.assignments.all().order_by("due_at", "created_at")
    exams = course.online_exams.all().order_by("-created_at")
    if student:
        lessons = lessons.filter(is_published=True)
        assignments = assignments.filter(is_published=True)
        exams = exams.filter(is_published=True)

    return render(
        request,
        "learning/course_detail.html",
        {
            "school": school,
            "course": course,
            "lessons": lessons,
            "assignments": assignments,
            "exams": exams,
            "can_manage": can_manage,
            "can_edit": can_edit,
            "teacher": teacher,
            "student": student,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def course_form_view(request, school_id, course_id=None):
    school, membership = get_school_access(request.user, school_id)
    teacher = _teacher_for_school(request.user, school)
    can_manage = can_manage_school(request.user, membership)
    if not can_manage and not teacher:
        return HttpResponseForbidden("You do not have permission to manage learning courses.")

    course = None
    if course_id is not None:
        course = get_object_or_404(
            Course.objects.select_related("class_subject__school_class"),
            pk=course_id,
            class_subject__school_class__school=school,
        )
        if not _can_manage_course_content(request.user, membership, teacher, course):
            return HttpResponseForbidden("You do not have permission to edit this course.")

    form = CourseForm(
        request.POST or None,
        instance=course,
        school=school,
        teacher=None if can_manage else teacher,
    )
    if request.method == "POST" and form.is_valid():
        saved_course = _save_validated_model(form, course, **({"class_subject": form.cleaned_data["class_subject"]} if course is None else {}))
        if saved_course:
            action = "update" if course else "create"
            record_audit_event(
                actor=request.user,
                action=action,
                request=request,
                model_name="Course",
                object_id=saved_course.pk,
                details=f"{'Updated' if course else 'Created'} learning course {saved_course.title}",
            )
            messages.success(request, "Learning course saved.")
            return redirect("learning:course-detail", school_id=school.pk, course_id=saved_course.pk)

    return render(
        request,
        "learning/manage_form.html",
        {
            "school": school,
            "form": form,
            "heading": "Edit course" if course else "Create course",
            "cancel_href": reverse(
                "learning:course-detail",
                args=[school.pk, course.pk],
            ) if course else reverse("learning:workspace", args=[school.pk]),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def lesson_form_view(request, school_id, course_id, lesson_id=None):
    school, membership = get_school_access(request.user, school_id)
    course = get_object_or_404(
        Course.objects.select_related("class_subject__school_class"),
        pk=course_id,
        class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not _can_manage_course_content(request.user, membership, teacher, course):
        return HttpResponseForbidden("You do not have permission to manage lessons for this course.")

    lesson = None
    if lesson_id is not None:
        lesson = get_object_or_404(Lesson, pk=lesson_id, course=course)
    form = LessonForm(
        request.POST or None,
        request.FILES or None,
        instance=lesson,
        course=course,
    )
    if request.method == "POST" and form.is_valid():
        saved_lesson = _save_validated_model(form, lesson, **({"course": course} if lesson is None else {}))
        if saved_lesson:
            record_audit_event(
                actor=request.user,
                action="update" if lesson else "create",
                request=request,
                model_name="Lesson",
                object_id=saved_lesson.pk,
                details=f"{'Updated' if lesson else 'Created'} lesson {saved_lesson.title}",
            )
            messages.success(request, "Lesson saved.")
            return redirect("learning:course-detail", school_id=school.pk, course_id=course.pk)

    return render(
        request,
        "learning/manage_form.html",
        {
            "school": school,
            "form": form,
            "heading": "Edit lesson" if lesson else "Add lesson",
            "cancel_href": reverse("learning:course-detail", args=[school.pk, course.pk]),
            "multipart": True,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def assignment_form_view(request, school_id, course_id, assignment_id=None):
    school, membership = get_school_access(request.user, school_id)
    course = get_object_or_404(
        Course.objects.select_related("class_subject__school_class"),
        pk=course_id,
        class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not _can_manage_course_content(request.user, membership, teacher, course):
        return HttpResponseForbidden("You do not have permission to manage assignments for this course.")

    assignment = None
    if assignment_id is not None:
        assignment = get_object_or_404(Assignment, pk=assignment_id, course=course)
    form = AssignmentForm(
        request.POST or None,
        instance=assignment,
        course=course,
    )
    if request.method == "POST" and form.is_valid():
        saved_assignment = _save_validated_model(
            form,
            assignment,
            **({"course": course} if assignment is None else {}),
        )
        if saved_assignment:
            record_audit_event(
                actor=request.user,
                action="update" if assignment else "create",
                request=request,
                model_name="Assignment",
                object_id=saved_assignment.pk,
                details=f"{'Updated' if assignment else 'Created'} assignment {saved_assignment.title}",
            )
            messages.success(request, "Assignment saved.")
            return redirect("learning:course-detail", school_id=school.pk, course_id=course.pk)

    return render(
        request,
        "learning/manage_form.html",
        {
            "school": school,
            "form": form,
            "heading": "Edit assignment" if assignment else "Create assignment",
            "cancel_href": reverse("learning:course-detail", args=[school.pk, course.pk]),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def exam_manage_view(request, school_id, course_id, exam_id=None):
    school, membership = get_school_access(request.user, school_id)
    course = get_object_or_404(
        Course.objects.select_related("class_subject__school_class"),
        pk=course_id,
        class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not _can_manage_course_content(request.user, membership, teacher, course):
        return HttpResponseForbidden("You do not have permission to manage exams for this course.")

    exam = None
    if exam_id is not None:
        exam = get_object_or_404(OnlineExam, pk=exam_id, course=course)

    if request.method == "POST" and request.POST.get("action") == "add_question":
        if exam is None:
            return HttpResponseForbidden("Save the exam before adding questions.")
        if exam.attempts.exists():
            messages.error(request, "Exam questions cannot be changed after students have submitted attempts.")
            return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)
        question_form = OnlineExamQuestionForm(request.POST, exam=exam)
        if question_form.is_valid():
            question = question_form.save(commit=False)
            question.exam = exam
            try:
                question.full_clean()
            except ValidationError as error:
                if hasattr(error, "message_dict"):
                    for field, errors in error.message_dict.items():
                        for message in errors:
                            question_form.add_error(field if field in question_form.fields else None, message)
                else:
                    question_form.add_error(None, error)
            else:
                question.save()
                record_audit_event(
                    actor=request.user,
                    action="create",
                    request=request,
                    model_name="OnlineExamQuestion",
                    object_id=question.pk,
                    details=f"Added question to {exam.title}",
                )
                messages.success(request, "Question added.")
                return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)
    else:
        question_form = OnlineExamQuestionForm(exam=exam) if exam else None

    form = OnlineExamForm(
        request.POST if request.method == "POST" and request.POST.get("action") != "add_question" else None,
        instance=exam,
        course=course,
    )
    if request.method == "POST" and request.POST.get("action") != "add_question" and form.is_valid():
        saved_exam = _save_validated_model(form, exam, **({"course": course} if exam is None else {}))
        if saved_exam:
            record_audit_event(
                actor=request.user,
                action="update" if exam else "create",
                request=request,
                model_name="OnlineExam",
                object_id=saved_exam.pk,
                details=f"{'Updated' if exam else 'Created'} online exam {saved_exam.title}",
            )
            messages.success(request, "Online exam saved.")
            return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=saved_exam.pk)

    return render(
        request,
        "learning/exam_manage.html",
        {
            "school": school,
            "course": course,
            "exam": exam,
            "form": form,
            "question_form": question_form,
            "questions": exam.questions.all() if exam else [],
            "heading": "Edit online exam" if exam else "Create online exam",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def exam_question_edit_view(request, school_id, course_id, exam_id, question_id):
    school, membership = get_school_access(request.user, school_id)
    course = get_object_or_404(
        Course.objects.select_related("class_subject__school_class"),
        pk=course_id,
        class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not _can_manage_course_content(request.user, membership, teacher, course):
        return HttpResponseForbidden("You do not have permission to manage questions for this course.")
    exam = get_object_or_404(OnlineExam, pk=exam_id, course=course)
    if exam.attempts.exists():
        messages.error(request, "Exam questions cannot be changed after students have submitted attempts.")
        return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)
    question = get_object_or_404(OnlineExamQuestion, pk=question_id, exam=exam)
    form = OnlineExamQuestionForm(request.POST or None, instance=question, exam=exam)
    if request.method == "POST" and form.is_valid():
        saved_question = _save_validated_model(form, question)
        if saved_question:
            record_audit_event(
                actor=request.user,
                action="update",
                request=request,
                model_name="OnlineExamQuestion",
                object_id=saved_question.pk,
                details=f"Updated a question in {exam.title}",
            )
            messages.success(request, "Exam question updated.")
            return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)
    return render(
        request,
        "learning/manage_form.html",
        {
            "school": school,
            "form": form,
            "heading": "Edit exam question",
            "cancel_href": reverse(
                "learning:exam-manage",
                args=[school.pk, course.pk, exam.pk],
            ),
        },
    )


@login_required
@require_http_methods(["POST"])
def exam_question_delete_view(request, school_id, course_id, exam_id, question_id):
    school, membership = get_school_access(request.user, school_id)
    course = get_object_or_404(
        Course.objects.select_related("class_subject__school_class"),
        pk=course_id,
        class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not _can_manage_course_content(request.user, membership, teacher, course):
        return HttpResponseForbidden("You do not have permission to manage questions for this course.")
    exam = get_object_or_404(OnlineExam, pk=exam_id, course=course)
    if exam.attempts.exists():
        messages.error(request, "Exam questions cannot be changed after students have submitted attempts.")
        return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)
    question = get_object_or_404(OnlineExamQuestion, pk=question_id, exam=exam)
    question.delete()
    record_audit_event(
        actor=request.user,
        action="delete",
        request=request,
        model_name="OnlineExamQuestion",
        object_id=question_id,
        details=f"Deleted a question from {exam.title}",
    )
    messages.success(request, "Exam question deleted.")
    return redirect("learning:exam-manage", school_id=school.pk, course_id=course.pk, exam_id=exam.pk)


@login_required
def lesson_detail_view(request, school_id, lesson_id):
    school, membership = get_school_access(request.user, school_id)
    lesson = get_object_or_404(
        Lesson.objects.select_related(
            "course__class_subject__school_class",
            "course__class_subject__subject",
        ),
        pk=lesson_id,
        course__class_subject__school_class__school=school,
    )
    can_manage = can_manage_school(request.user, membership)
    teacher = _teacher_for_school(request.user, school)
    allowed = can_manage or _can_teach_course(teacher, lesson.course)
    student = _student_for_course(request.user, membership, school, lesson.course)
    if student and lesson.course.is_published and lesson.is_published:
        allowed = True
    if not allowed:
        return HttpResponseForbidden("You do not have permission to view this lesson.")

    return render(
        request,
        "learning/lesson_detail.html",
        {
            "school": school,
            "lesson": lesson,
            "student": student,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def assignment_detail_view(request, school_id, assignment_id):
    school, membership = get_school_access(request.user, school_id)
    assignment = get_object_or_404(
        Assignment.objects.select_related(
            "course__class_subject__school_class",
            "course__class_subject__subject",
        ),
        pk=assignment_id,
        course__class_subject__school_class__school=school,
    )
    can_manage = can_manage_school(request.user, membership)
    teacher = _teacher_for_school(request.user, school)
    can_grade = can_manage or _can_teach_course(teacher, assignment.course)
    student = _student_for_course(request.user, membership, school, assignment.course)

    if student and assignment.course.is_published and assignment.is_published:
        can_view = True
    else:
        can_view = can_grade
    if not can_view:
        return HttpResponseForbidden("You do not have permission to access this assignment.")

    submission = None
    form = None
    is_past_due = bool(assignment.due_at and timezone.now() > assignment.due_at)
    if student:
        submission = AssignmentSubmission.objects.filter(
            assignment=assignment,
            student=student,
        ).first()
        if request.method == "POST":
            if is_past_due:
                messages.error(request, "The submission deadline has passed.")
                return redirect("learning:assignment-detail", school_id=school.pk, assignment_id=assignment.pk)
            if submission and submission.graded_at:
                messages.error(request, "This submission has already been graded and can no longer be changed.")
                return redirect("learning:assignment-detail", school_id=school.pk, assignment_id=assignment.pk)
        instance = submission or AssignmentSubmission(assignment=assignment, student=student)
        form = AssignmentSubmissionForm(
            request.POST or None,
            request.FILES or None,
            instance=instance,
        )
        if request.method == "POST" and form.is_valid():
            saved_submission = form.save(commit=False)
            saved_submission.assignment = assignment
            saved_submission.student = student
            try:
                saved_submission.full_clean()
                saved_submission.save()
            except ValidationError as error:
                for field, errors in error.message_dict.items():
                    for message in errors:
                        form.add_error(field if field in form.fields else None, message)
            else:
                record_audit_event(
                    actor=request.user,
                    action="create" if submission is None else "update",
                    request=request,
                    model_name="AssignmentSubmission",
                    object_id=saved_submission.pk,
                    details=f"Submitted work for {assignment.title}",
                )
                messages.success(request, "Your assignment submission has been saved.")
                return redirect("learning:assignment-detail", school_id=school.pk, assignment_id=assignment.pk)

    submissions = []
    if can_grade:
        submissions = list(
            assignment.submissions.select_related("student", "graded_by").order_by("student__last_name", "student__first_name")
        )
        for item in submissions:
            item.grade_form = GradeSubmissionForm(submission=item)

    return render(
        request,
        "learning/assignment_detail.html",
        {
            "school": school,
            "assignment": assignment,
            "student": student,
            "submission": submission,
            "form": form,
            "can_grade": can_grade,
            "submissions": submissions,
            "is_past_due": is_past_due,
        },
    )


@login_required
@require_http_methods(["POST"])
def assignment_submission_grade_view(request, school_id, assignment_id, submission_id):
    school, membership = get_school_access(request.user, school_id)
    assignment = get_object_or_404(
        Assignment.objects.select_related("course__class_subject__school_class"),
        pk=assignment_id,
        course__class_subject__school_class__school=school,
    )
    teacher = _teacher_for_school(request.user, school)
    if not can_manage_school(request.user, membership) and not _can_teach_course(teacher, assignment.course):
        return HttpResponseForbidden("You do not have permission to grade this assignment.")

    submission = get_object_or_404(
        AssignmentSubmission.objects.select_related("student"),
        pk=submission_id,
        assignment=assignment,
    )
    form = GradeSubmissionForm(request.POST, submission=submission)
    if form.is_valid():
        submission.score = form.cleaned_data["score"]
        submission.feedback = form.cleaned_data["feedback"]
        submission.graded_by = request.user
        submission.graded_at = timezone.now()
        submission.full_clean()
        submission.save(update_fields=("score", "feedback", "graded_by", "graded_at", "submitted_at"))
        record_audit_event(
            actor=request.user,
            action="update",
            request=request,
            model_name="AssignmentSubmission",
            object_id=submission.pk,
            details=f"Graded {submission.student} for {assignment.title}",
        )
        messages.success(request, f"Grade saved for {submission.student.full_name}.")
    else:
        messages.error(request, "Enter a valid score and feedback before saving the grade.")
    return redirect("learning:assignment-detail", school_id=school.pk, assignment_id=assignment.pk)


@login_required
@require_http_methods(["GET", "POST"])
def online_exam_attempt_view(request, school_id, exam_id):
    school, membership = get_school_access(request.user, school_id)
    exam = get_object_or_404(
        OnlineExam.objects.select_related(
            "course__class_subject__school_class",
            "course__class_subject__subject",
        ).prefetch_related("questions"),
        pk=exam_id,
        course__class_subject__school_class__school=school,
    )
    can_manage = can_manage_school(request.user, membership)
    teacher = _teacher_for_school(request.user, school)
    can_grade = can_manage or _can_teach_course(teacher, exam.course)
    student = _student_for_course(request.user, membership, school, exam.course)
    if not student and can_grade:
        attempts = exam.attempts.select_related("student").order_by(
            "student__last_name",
            "student__first_name",
        )
        return render(
            request,
            "learning/online_exam_results.html",
            {
                "school": school,
                "exam": exam,
                "attempts": attempts,
            },
        )
    if not student or not exam.course.is_published or not exam.is_published:
        return HttpResponseForbidden("You do not have permission to take this online exam.")

    attempt = OnlineExamAttempt.objects.filter(exam=exam, student=student).first()
    now = timezone.now()
    is_not_open = bool(exam.opens_at and now < exam.opens_at)
    is_closed = bool(exam.closes_at and now > exam.closes_at)
    questions = list(exam.questions.all())
    form = None

    if request.method == "POST" and not attempt and not is_not_open and not is_closed and questions:
        form = OnlineExamAttemptForm(request.POST, exam=exam)
        if form.is_valid():
            answers, score = form.answers_and_score()
            try:
                with transaction.atomic():
                    attempt = OnlineExamAttempt(
                        exam=exam,
                        student=student,
                        submitted_at=timezone.now(),
                        answers=answers,
                        score=score,
                    )
                    attempt.full_clean()
                    attempt.save()
            except IntegrityError:
                attempt = OnlineExamAttempt.objects.filter(exam=exam, student=student).first()
                if attempt is None:
                    raise
                messages.info(request, "An exam attempt has already been submitted for this student.")
            else:
                record_audit_event(
                    actor=request.user,
                    action="create",
                    request=request,
                    model_name="OnlineExamAttempt",
                    object_id=attempt.pk,
                    details=f"Submitted online exam {exam.title}",
                )
                messages.success(request, "Your exam has been submitted.")
            return redirect("learning:online-exam-attempt", school_id=school.pk, exam_id=exam.pk)
    elif request.method == "POST" and not attempt:
        messages.error(request, "This exam is not currently available for submission.")

    if not attempt and questions:
        form = form or OnlineExamAttemptForm(exam=exam)

    return render(
        request,
        "learning/online_exam_attempt.html",
        {
            "school": school,
            "exam": exam,
            "attempt": attempt,
            "form": form,
            "questions": questions,
            "is_not_open": is_not_open,
            "is_closed": is_closed,
        },
    )
