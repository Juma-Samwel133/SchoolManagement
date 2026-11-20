from django.contrib import admin

from .models import AcademicYear, Exam, GradeBand, Mark, ReportCardComment, Term


class TermInline(admin.TabularInline):
    model = Term
    extra = 0


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
    list_display = ("name", "school", "start_date", "end_date", "is_current")
    list_filter = ("school", "is_current")
    inlines = [TermInline]


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ("name", "term", "school_class", "subject", "scheduled_date", "maximum_score")
    list_filter = ("term__academic_year__school", "term", "school_class", "subject")


@admin.register(Mark)
class MarkAdmin(admin.ModelAdmin):
    list_display = ("student", "exam", "score", "recorded_by", "updated_at")
    list_filter = ("exam__term__academic_year__school", "exam")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")


@admin.register(GradeBand)
class GradeBandAdmin(admin.ModelAdmin):
    list_display = ("label", "school", "minimum_percentage")
    list_filter = ("school",)


@admin.register(ReportCardComment)
class ReportCardCommentAdmin(admin.ModelAdmin):
    list_display = ("student", "term", "author", "updated_at")
    list_filter = ("term__academic_year__school", "term")
    search_fields = ("student__admission_number", "student__first_name", "student__last_name")
