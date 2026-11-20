from django.db import DatabaseError, connection
from rest_framework.throttling import AnonRateThrottle
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.organizations.models import School


class SchoolHubTokenSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = {
            "id": self.user.pk,
            "username": self.user.get_username(),
            "role": self.user.role,
            "school_ids": list(
                self.user.school_memberships.filter(is_active=True)
                .order_by("school_id")
                .values_list("school_id", flat=True)
            ),
        }
        return data


class SchoolHubTokenView(TokenObtainPairView):
    serializer_class = SchoolHubTokenSerializer
    throttle_classes = [AnonRateThrottle]


@api_view(["GET"])
@permission_classes([AllowAny])
def health_view(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return Response(
            {"status": "unavailable", "database": "unavailable"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return Response({"status": "ok", "database": "ok"})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def schools_view(request):
    if request.user.role == "super_admin":
        schools = School.objects.all().order_by("name")
    else:
        schools = School.objects.filter(
            members__user=request.user,
            members__is_active=True,
        ).distinct().order_by("name")

    return Response(
        [
            {"id": school.pk, "name": school.name, "code": school.code, "county": school.county}
            for school in schools
        ]
    )
